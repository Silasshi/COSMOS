"""Step c, drawing: the working base, the cost estimate and the edited images.

  base      the working base: the original image scaled to a legal output size -> 02-base.json, working-base.png
  estimate  the images the phenomenon still needs and what they will cost
  edit      one image of every gold version, one call each
            -> 02-editing/<candidate>/<k>.png, calls/, 02-editing.json

Editing goes through the OpenAI image-editing endpoint with the dated snapshot named in every
request. A 401, 402 or 403 answer, or a 429 for an exhausted balance, stops the whole run at once: it
means a wrong key or no balance, and no amount of waiting fixes it. Every call has its own record
under calls/ (the request without the image, the full string sent and its hash, the base and output
hashes, status, time, the token usage and the cost computed from it, the request id). An image drawn
through OpenRouter keeps its record too (calls/served-<generation id>.json names the snapshot that
served it) and is summarized the same way.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cosmos.io import read_json, sha256_file, stamp, write_json
from cosmos.providers import openai_api

from .instruction import PROMPT_FILE, load_card, run_dir, scene_dir, string_errors

EDIT_MODEL = "gpt-image-2.5-sunburst-2026-09-08"   # the dated snapshot, named in every request
EDIT_PROVIDER = "OpenAI"
QUALITY = "high"
EDIT_WORKERS = 6                           # calls in flight at once; n=1 per call (n>1 is drawn serially)
EDIT_RETRIES = 2                           # a mechanical failure of one image is tried at most twice more
RETRY_WAIT = (10, 30)
STOP_STATUS = (401, 402, 403)              # wrong key or no balance: stop, do not wait
MIN_PIXELS, MAX_PIXELS, MAX_SIDE = 655_360, 2560 * 1440, 3840


class Stop(RuntimeError):
    """An answer that no retry can fix (key or balance): the run stops here."""


# ---------------------------------------------------------------- step: base


def working_size(w: int, h: int) -> tuple[int, int]:
    """The legal output size closest to the original image's aspect ratio: both sides multiples of 16,
    at least MIN_PIXELS and at most MAX_PIXELS pixels, no side over MAX_SIDE, aspect within 1:3..3:1.
    The pixel count follows the image's own, clamped into that range."""
    aspect = min(max(w / h, 1 / 3), 3.0)
    want = min(max(w * h, MIN_PIXELS), MAX_PIXELS)
    best = None
    for W in range(16, MAX_SIDE + 1, 16):
        for H in {max(16, math.floor(W / aspect / 16) * 16), max(16, math.ceil(W / aspect / 16) * 16)}:
            if H > MAX_SIDE or not (MIN_PIXELS <= W * H <= MAX_PIXELS) or not (1 / 3 <= W / H <= 3):
                continue
            key = (abs(math.log((W / H) / aspect)) > 0.01, abs(W * H - want), abs(math.log((W / H) / aspect)))
            if best is None or key < best[0]:
                best = (key, (W, H))
    return best[1]


def cmd_base(ws: Path, phen_id: str) -> dict:
    from PIL import Image
    d = run_dir(ws, phen_id)
    out = d / "02-base.json"
    if out.exists():
        return read_json(out)
    card = load_card(ws, phen_id)
    src = scene_dir(ws, phen_id) / "candidates" / card["original_image"]["local_file"]
    im = Image.open(src).convert("RGB")
    W, H = working_size(*im.size)
    base = im.resize((W, H), Image.LANCZOS)
    base.save(d / "working-base.png")
    rec = {"phen_id": phen_id, "original_image": card["original_image"]["local_file"], "original_image_sha256": sha256_file(src), "original_image_size": list(im.size),
           "working_size": [W, H], "working_base": "working-base.png", "working_base_sha256": sha256_file(d / "working-base.png"),
           "made": stamp()}
    write_json(out, rec)
    print(f"{phen_id}: working base {W}x{H} from {im.size[0]}x{im.size[1]}")
    return rec


# ---------------------------------------------------------------- step: estimate


def price_per_image(W: int, H: int) -> float:
    """A cautious price for one image at QUALITY: the original image as input costs about 0.008 to
    0.0125 USD (more for a bigger one), the output about 745 image tokens per megapixel at 30 USD per
    million (an upper line through the measured prices)."""
    mp = W * H / 1e6
    return round(0.02 + 30e-6 * 745 * mp, 4)


def plan(ws: Path, phen_id: str) -> list[tuple[str, int]]:
    """(candidate id, k) of every image the phenomenon still needs."""
    d = run_dir(ws, phen_id)
    prompts = read_json(d / "01-editing-instructions.json")
    return [(v["candidate_id"], k) for v in prompts["variants"] for k in range(1, v["images"] + 1)
            if not (d / "02-editing" / v["candidate_id"] / f"{k}.png").exists()]


def estimate(ws: Path, phen_id: str) -> dict:
    base = read_json(run_dir(ws, phen_id) / "02-base.json")
    todo = plan(ws, phen_id)
    each = price_per_image(*base["working_size"])
    return {"phen_id": phen_id, "images": len(todo), "size": base["working_size"], "per_image": each,
            "usd": round(each * len(todo), 3)}


# ---------------------------------------------------------------- step: edit


def call_edit(d: Path, base_png: bytes, base_sha: str, size: tuple[int, int], cand: str, k: int, sent: str, sent_sha: str,
              prompt_version: str) -> dict:
    """One image: up to EDIT_RETRIES more attempts on a server or network failure; every attempt
    has its own record. Returns the last record."""
    from PIL import Image
    form = {"model": EDIT_MODEL, "prompt": sent, "size": f"{size[0]}x{size[1]}", "quality": QUALITY, "n": "1",
            "output_format": "png"}
    for attempt in range(1, EDIT_RETRIES + 2):
        rec = {"step": "edit", "candidate_id": cand, "k": k, "attempt": attempt, "model": EDIT_MODEL, "provider": EDIT_PROVIDER,
               "quality": QUALITY, "size": form["size"], "prompt_version": prompt_version, "sent": sent, "sent_sha256": sent_sha,
               "base_sha256": base_sha, "time": stamp(), "billing": "openai"}
        t0 = time.time()
        try:
            r = openai_api.images_edit(form, base_png)
            rec.update(status=r.status_code, generation_id=r.headers.get("x-request-id", ""))
            js = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"raw": r.text[:2000]}
        except Exception as exc:                 # network or timeout: a mechanical failure, retried
            rec.update(status="exception", error=repr(exc)[:500])
            js, r = {}, None
        rec["seconds"] = round(time.time() - t0, 1)
        if r is not None and r.status_code == 200 and js.get("data"):
            raw = base64.b64decode(js["data"][0]["b64_json"])
            img = Image.open(io.BytesIO(raw))
            out = d / "02-editing" / cand / f"{k}.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            if img.format != "PNG":
                buf = io.BytesIO()
                img.save(buf, "PNG")
                raw = buf.getvalue()
            out.write_bytes(raw)
            rec.update(usage=js.get("usage"), cost_usd=openai_api.image_cost(js.get("usage")),
                       output={"file": out.relative_to(d).as_posix(), "sha256": hashlib.sha256(raw).hexdigest(), "size": list(img.size)})
        else:
            rec.update(error=rec.get("error") or (js.get("error") if isinstance(js, dict) else None) or str(js)[:800],
                       usage=(js or {}).get("usage"), cost_usd=openai_api.image_cost((js or {}).get("usage")))
        write_json(d / "calls" / f"edit-{cand}-{k}-a{attempt}-{stamp()}.json", rec)
        if rec.get("output"):
            return rec
        no_balance = rec.get("status") == 429 and openai_api.INSUFFICIENT.search(json.dumps(rec.get("error")))
        if rec.get("status") in STOP_STATUS or no_balance:
            raise Stop(f"{cand} #{k}: OpenAI answered {rec['status']}: {str(rec.get('error'))[:300]}")
        retryable = rec.get("status") == "exception" or (isinstance(rec.get("status"), int) and (rec["status"] >= 500 or rec["status"] == 429))
        if not retryable or attempt > EDIT_RETRIES:
            return rec
        time.sleep(RETRY_WAIT[min(attempt - 1, len(RETRY_WAIT) - 1)])
    return rec


def edit_records(d: Path) -> list[dict]:
    """Every image attempt's record, known by its step: the writer's calls (step "editing-instruction") and
    the generation lookups share calls/ with them and are not edits."""
    return [r for r in (read_json(f) for f in sorted((d / "calls").glob("*.json"))) if r.get("step") == "edit"]


def served_by(r: dict, looked_up: dict[str, dict]) -> dict | None:
    """The model and provider that drew an image: the dated snapshot an OpenAI call named, or for an
    image drawn through OpenRouter the snapshot its generation lookup found (calls/served-<id>.json)."""
    if r.get("billing") == "openai":
        return {"model": r["model"], "provider": r.get("provider", EDIT_PROVIDER)}
    return looked_up.get(r.get("generation_id", ""))


def summarize(ws: Path, phen_id: str) -> dict:
    """02-editing.json, recomputed from the call records: every image, the machine checks, the cost.
    A phenomenon drawn by more than one snapshot is in state "next wave": one phenomenon, one pen, so
    it is drawn again, whole, in the next wave."""
    d = run_dir(ws, phen_id)
    prompts = read_json(d / "01-editing-instructions.json")
    base = read_json(d / "02-base.json")
    recs = edit_records(d)
    served = {r["generation_id"]: r for r in (read_json(f) for f in (d / "calls").glob("served-*.json"))}
    variants, problems, snapshots = [], [], set()
    for v in prompts["variants"]:
        images = []
        for k in range(1, v["images"] + 1):
            ok_recs = [r for r in recs if r["candidate_id"] == v["candidate_id"] and r["k"] == k and r.get("output")]
            if not ok_recs:
                problems.append(f"{v['candidate_id']} #{k}: no image")
                continue
            r = max(ok_recs, key=lambda x: (x["time"], x["attempt"]))   # the latest drew the file there now
            s = served_by(r, served)
            checks = []
            if r["output"]["size"] != list(base["working_size"]):
                checks.append(f"size {r['output']['size']} is not the working size {base['working_size']}")
            if r.get("sent") != v["sent"]:
                checks.append("the string sent differs from the frozen prompt")
            if not s:
                checks.append("served model not found")
            elif not str(s["model"]).startswith(r["model"]) or s.get("provider") != EDIT_PROVIDER:
                checks.append(f"served by {s['model']} at {s.get('provider')}, not {r['model']} at {EDIT_PROVIDER}")
            else:
                snapshots.add(s["model"])
            images.append({"k": k, "file": r["output"]["file"], "sha256": r["output"]["sha256"], "generation_id": r.get("generation_id"),
                           "served": s["model"] if s else "", "cost_usd": r.get("cost_usd", 0.0), "checks": checks})
            problems += [f"{v['candidate_id']} #{k}: {g}" for g in checks]
        variants.append({"candidate_id": v["candidate_id"], "is_real": v["is_real"], "images": images})
    mixed = len(snapshots) > 1
    if mixed:
        problems.append(f"the phenomenon was drawn by more than one snapshot: {sorted(snapshots)}")
    cost = round(sum(r.get("cost_usd") or 0.0 for r in recs), 6)
    rec = {"phen_id": phen_id, "model": EDIT_MODEL, "quality": QUALITY, "working_size": base["working_size"],
           "snapshot": sorted(snapshots)[0] if len(snapshots) == 1 else "", "variants": variants, "problems": problems,
           "calls": len(recs), "failed_calls": sum(1 for r in recs if not r.get("output")), "cost_usd": cost,
           "state": "next wave" if mixed else "done" if not problems else "problems", "summarized": stamp()}
    write_json(d / "02-editing.json", rec)
    return rec


def cmd_edit(ws: Path, phen_id: str) -> dict:
    """Draw every image the phenomenon still needs, then summarize."""
    d = run_dir(ws, phen_id)
    prompts = read_json(d / "01-editing-instructions.json")
    if prompts.get("check_errors"):
        raise SystemExit(f"{phen_id}: the editing instructions failed their check; nothing to draw")
    if prompts["prompt_file_sha256"] != sha256_file(PROMPT_FILE):
        raise SystemExit(f"{phen_id}: the instructions were written under another version of {PROMPT_FILE.name}; write them again")
    if string_errors(prompts):
        raise SystemExit(f"{phen_id}: {'; '.join(string_errors(prompts))}; write the instructions again")
    base = read_json(d / "02-base.json")
    base_png = d / base["working_base"]
    png, base_sha = base_png.read_bytes(), sha256_file(base_png)
    sent = {v["candidate_id"]: v for v in prompts["variants"]}
    todo = plan(ws, phen_id)
    print(f"{phen_id}: {len(todo)} images to draw at {base['working_size'][0]}x{base['working_size'][1]}, {QUALITY}", flush=True)

    def one(job):
        cand, k = job
        v = sent[cand]
        rec = call_edit(d, png, base_sha, tuple(base["working_size"]), cand, k, v["sent"], v["sent_sha256"], prompts["prompt_version"])
        print(f"  {cand} #{k}: {rec.get('status')} {rec.get('seconds')}s ${rec.get('cost_usd')}", flush=True)
        return rec

    with ThreadPoolExecutor(max_workers=EDIT_WORKERS) as pool:
        list(pool.map(one, todo))
    rec = summarize(ws, phen_id)
    print(f"{phen_id}: {sum(len(v['images']) for v in rec['variants'])} images, ${rec['cost_usd']}, state {rec['state']}"
          + (f"; {rec['problems']}" if rec["problems"] else ""), flush=True)
    return rec
