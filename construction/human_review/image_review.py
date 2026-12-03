"""The image review: a person looks at the original image and every edited version of one phenomenon and says
which versions do not work; the author's decisions are applied on top.

What the person is shown (see `review_sheet`, the sheet, and the causal chain of `construction.c_generation`):
the law in the real world in one plain sentence; every version's line, the real one first (the law as it holds in
this version, what in the image it acts on, what the picture should show); the context sentences, so that the
person understands the scene; and one picture of the original image and every version side by side, each labelled
in its corner. The person ticks the versions that do not work (or none): a version works unless it is ticked, its
line makes sense and its image shows what the line says, and it otherwise looks like the original image and like a
real image. Only images that passed the machine checks of the editing step are shown; a version drawn more
than once shows the first of them.

The person's answers are a small JSON file, {"ticked": ["Version 2", ...], "comment": "..."} (version numbers are
accepted too); `pull` turns it into the review record <run>/03-review.json. The author's decisions (holding a
version, accepting one against the person's answer, accepting the whole phenomenon without a review) are events in
the phenomenon's events.jsonl; `settle` applies them to a review record, and every later read of the answers
applies them again.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from cosmos import records
from cosmos.io import read_json, set_aside, sha256_file, stamp, write_json
from cosmos.paths import Workspace

SHEET_WIDTH = 1480          # twice the width the page shows an image at, so it stays sharp zoomed in
LABEL, ORIGINAL = "Version {v}", "Original"
FAILS_QUESTION = "Which versions do not work?"
FAILS_NOTE = ("Does not work: its line does not make sense, or the picture does not show what it says, "
              "or apart from that it differs plainly from the original image or does not look like a real image. "
              "Version 1 should look the same as the original image.")
HELD, ACCEPTED = "version held by the author", "version accepted by the author"
AUTHOR_EVENTS = {HELD: "held", ACCEPTED: "live"}
SCENE_ACCEPTED = "images accepted by the author"


def run_dir(ws: Path, phen_id: str) -> Path:
    d = Workspace(ws).image_runs / phen_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def shown(ws: Path, phen_id: str) -> list[dict]:
    """The versions on the page, each with its first image that passed the editing checks."""
    ed = read_json(run_dir(ws, phen_id) / "02-editing.json")
    out = []
    for v in ed["variants"]:
        imgs = sorted((i for i in v["images"] if not i["checks"]), key=lambda i: i["k"])[:1]
        out.append({"candidate_id": v["candidate_id"], "is_real": v["is_real"],
                    "choices": [{"n": 1, "k": i["k"], "file": i["file"], "sha256": i["sha256"]} for i in imgs]})
    return [v for v in out if v["choices"]]


def versions(ws: Path, phen_id: str) -> list[dict]:
    """The versions as the person sees them, numbered from 1 in the order of `shown`."""
    return [{"v": i, "candidate_id": v["candidate_id"], "is_real": v["is_real"], "choices": v["choices"]}
            for i, v in enumerate(shown(ws, phen_id), 1)]


def panels(ws: Path, phen_id: str) -> list[tuple[str, str]]:
    """(label, run-relative file) of the sheet's pictures: the original image, then every version."""
    base = read_json(run_dir(ws, phen_id) / "02-base.json")
    return [(ORIGINAL, base["working_base"])] + [(LABEL.format(v=v["v"]), v["choices"][0]["file"]) for v in versions(ws, phen_id)]


def font(size: int):
    from PIL import ImageFont

    for name in ("DejaVuSans.ttf", "Arial.ttf", "arial.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def sheet(d: Path, panel_list: list[tuple[str, str]]) -> str:
    """One picture of the original image and every version side by side, each named in its upper left corner:
    two to a row (three for an upright image), SHEET_WIDTH wide. panel_list: (name, run-relative file), all of the
    working size. Written once under <run>/review-sheet/, named by what it shows; returns its run-relative path."""
    from PIL import Image, ImageDraw

    key = hashlib.sha256(json.dumps([(n, sha256_file(d / f)) for n, f in panel_list]).encode("utf-8")).hexdigest()[:12]
    rel = f"review-sheet/sheet-{key}.png"
    if (d / rel).exists():
        return rel
    ims = [Image.open(d / f).convert("RGB") for _, f in panel_list]
    w, h = ims[0].size
    cols = min(len(ims), 3 if h > 1.15 * w else 2)
    gap = 16
    pw = (SHEET_WIDTH - gap * (cols - 1)) // cols
    ph = round(pw * h / w)
    rows = -(-len(ims) // cols)
    out = Image.new("RGB", (SHEET_WIDTH, rows * ph + gap * (rows - 1)), "white")
    draw, f = ImageDraw.Draw(out), font(max(22, pw // 16))
    for i, ((name, _), im) in enumerate(zip(panel_list, ims)):
        x, y = (i % cols) * (pw + gap), (i // cols) * (ph + gap)
        out.paste(im.resize((pw, ph), Image.LANCZOS), (x, y))
        left, top, right, bottom = draw.textbbox((0, 0), name, font=f)
        pad = f.size // 3
        draw.rectangle([x, y, x + right - left + 2 * pad, y + bottom - top + 2 * pad], fill="black")
        draw.text((x + pad - left, y + pad - top), name, font=f, fill="white")
    (d / rel).parent.mkdir(parents=True, exist_ok=True)
    out.save(d / rel)
    return rel


def review_sheet(ws: Path, phen_id: str) -> Path:
    """The sheet of this phenomenon's original image and versions; returns the file."""
    d = run_dir(ws, phen_id)
    return d / sheet(d, panels(ws, phen_id))


def parse(answers: dict, variants: list[dict]) -> tuple[set[int], str]:
    """One set of answers -> the numbers of the versions ticked as not working, and the comment. A tick is a
    label ("Version 2") or a number; "All work" and anything else that names no version is no tick."""
    nums = {v["v"] for v in variants}
    fails = set()
    for t in answers.get("ticked") or []:
        n = t if isinstance(t, int) else int(m.group(1)) if (m := re.fullmatch(r"\s*Version\s+(\d+)\s*", str(t))) else None
        if n in nums:
            fails.add(n)
    return fails, (answers.get("comment") or "").strip()


def author_decisions(ws: Path, phen_id: str) -> dict[str, tuple[str, str]]:
    """{candidate_id: (held or live, why)}: the author's latest decision on each version against the person's
    answer, from the phenomenon's events.jsonl."""
    f = Workspace(ws).events(phen_id)
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.exists() else []
    return {e["candidate_id"]: (AUTHOR_EVENTS[e["event"]], e["why"]) for e in rows if e.get("event") in AUTHOR_EVENTS}


def author_holds(ws: Path, phen_id: str) -> dict[str, str]:
    """{candidate_id: why} of the versions the author's latest decision holds."""
    return {c: why for c, (kind, why) in author_decisions(ws, phen_id).items() if kind == "held"}


def author_lives(ws: Path, phen_id: str) -> dict[str, str]:
    """{candidate_id: why} of the versions the author's latest decision accepts."""
    return {c: why for c, (kind, why) in author_decisions(ws, phen_id).items() if kind == "live"}


def settle(record: dict, holds: dict[str, str], lives: dict[str, str] | None = None) -> dict:
    """Apply the author's decisions to a review record, then work out the scene: accepted when its real version
    and at least one counterfactual one are live, held otherwise. A version the author accepted is live whatever
    the person answered (the answer stays as its verdict); one the author held is held."""
    for v in record["variants"]:
        if v["candidate_id"] in (lives or {}):
            v.pop("held_by_author", None)
            v.update(state="live", accepted_by_author=lives[v["candidate_id"]])
        if v["candidate_id"] in holds:
            v.pop("accepted_by_author", None)
            v.update(state="held", held_by_author=holds[v["candidate_id"]])
    real_live = any(v["is_real"] and v["state"] == "live" for v in record["variants"])
    cf_live = any(not v["is_real"] and v["state"] == "live" for v in record["variants"])
    record.update(scene="accepted" if real_live and cf_live else "held",
                  held=[v["candidate_id"] for v in record["variants"] if v["state"] == "held"])
    return record


def review_variants(ws: Path, phen_id: str, fails: set[int] | None = None) -> list[dict]:
    """The record's variants for the versions shown: live when it works (not in `fails`), held when ticked."""
    d = run_dir(ws, phen_id)
    served = {i["sha256"]: i for v in read_json(d / "02-editing.json")["variants"] for i in v["images"]}
    out = []
    for v in versions(ws, phen_id):
        c = v["choices"][0]
        img = served[c["sha256"]]
        failed = v["v"] in (fails or set())
        out.append({"candidate_id": v["candidate_id"], "is_real": v["is_real"], "verdict": "fails" if failed else "works",
                    "state": "held" if failed else "live",
                    "image": {"file": c["file"], "sha256": c["sha256"], "k": c["k"], "generation_id": img["generation_id"],
                              "served": img["served"]}})
    return out


def pull(ws: Path, phen_id: str, answers: dict, reviewer: str = "") -> dict:
    """Read the person's answers into the review record <run>/03-review.json. A version that works is live; one
    ticked as not working is held until the held versions are looked at together, with the person's comment; a
    version the author held stays held whatever the answer (`settle`). The same answers read again change nothing."""
    d = run_dir(ws, phen_id)
    out_f = d / "03-review.json"
    submitted = answers.get("submitted") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if out_f.exists() and read_json(out_f).get("submitted") == submitted:
        return read_json(out_f)
    fails, comment = parse(answers, versions(ws, phen_id))
    ed = read_json(d / "02-editing.json")
    record = settle({"phen_id": phen_id, "form_id": "", "language": "", "reviewer": reviewer, "submitted": submitted, "submissions": 1,
                     "snapshot": ed.get("snapshot", ""), "variants": review_variants(ws, phen_id, fails), "comment": comment,
                     "read": stamp()},
                    author_holds(ws, phen_id), author_lives(ws, phen_id))
    set_aside(d, ["03-review.json"])
    write_json(out_f, record)
    live = sum(v["state"] == "live" for v in record["variants"])
    print(f"{phen_id}: review {record['scene']} ({live} of {len(record['variants'])} versions work)")
    return record


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def resettle(ws: Path, phen_id: str) -> dict | None:
    """Settle the review record again with the author's decisions as they stand; None when there is no record."""
    d = run_dir(ws, phen_id)
    f = d / "03-review.json"
    if not f.exists():
        return None
    rec = settle(read_json(f), author_holds(ws, phen_id), author_lives(ws, phen_id))
    set_aside(d, ["03-review.json"])
    write_json(f, rec)
    return rec


def hold_version(ws: Path, phen_id: str, variant: str, by: str, why: str) -> None:
    """Hold one version against the person's answer: the event goes to events.jsonl and the review record is
    settled again; every later read of the answers applies it too, so the version stays held."""
    records.append_event(ws, phen_id, {"time": now(), "who": by, "event": HELD, "candidate_id": variant,
                                       "what": f"version {variant} held whatever the person's answer says", "why": why})
    rec = resettle(ws, phen_id)
    if rec is None:
        print(f"{phen_id}: version {variant} held; the review is not read back yet, and its read-back will hold it", flush=True)
    else:
        print(f"{phen_id}: version {variant} held; scene {rec['scene']} ({sum(v['state'] == 'live' for v in rec['variants'])} "
              f"of {len(rec['variants'])} versions live)", flush=True)


def accept_version(ws: Path, phen_id: str, variant: str, by: str, why: str) -> None:
    """Accept one version against the person's answer: the event goes to events.jsonl and the review record is
    settled again, so the version stays live however the answers read."""
    if not (run_dir(ws, phen_id) / "03-review.json").exists():
        raise SystemExit(f"{phen_id}: its review is not read back; accept the whole phenomenon instead (accept without a variant)")
    records.append_event(ws, phen_id, {"time": now(), "who": by, "event": ACCEPTED, "candidate_id": variant,
                                       "what": f"version {variant} live whatever the person's answer says", "why": why})
    rec = resettle(ws, phen_id)
    print(f"{phen_id}: version {variant} accepted; scene {rec['scene']} ({sum(v['state'] == 'live' for v in rec['variants'])} "
          f"of {len(rec['variants'])} versions live)", flush=True)


def accept_scene(ws: Path, phen_id: str, by: str, why: str) -> dict:
    """Accept the images of a phenomenon by the author's decision, without the person's review: the review
    record is written from the versions shown, every one live but those the author held, with who accepted and
    why in place of the person's answer."""
    d = run_dir(ws, phen_id)
    if (d / "03-review.json").exists():
        raise SystemExit(f"{phen_id}: its review is read back already; accept single versions instead")
    when, ed = now(), read_json(d / "02-editing.json")
    record = settle({"phen_id": phen_id, "form_id": "", "language": "", "reviewer": "", "accepted_by_author": {"by": by, "why": why},
                     "submitted": when, "submissions": 0, "snapshot": ed.get("snapshot", ""),
                     "variants": review_variants(ws, phen_id), "comment": "", "read": stamp()},
                    author_holds(ws, phen_id), author_lives(ws, phen_id))
    write_json(d / "03-review.json", record)
    live = sum(v["state"] == "live" for v in record["variants"])
    records.append_event(ws, phen_id, {"time": when, "who": by, "event": SCENE_ACCEPTED,
                                       "what": f"images accepted by the author without the person's review: scene {record['scene']}, "
                                               f"{live} of {len(record['variants'])} versions live", "why": why})
    print(f"{phen_id}: images accepted; scene {record['scene']} ({live} of {len(record['variants'])} versions live)", flush=True)
    return record
