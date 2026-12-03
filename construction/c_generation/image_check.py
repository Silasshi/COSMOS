"""The image check: every released image is looked at by two checkers of different phenomena, Claude
Opus 5.5 on the Anthropic API and GPT-6.1 Sol on the OpenAI API, each seeing the original image next to it
and told what the image should show. The call is the VLM as judge
(prompts/construction/c_generation/prompt05-vlm-as-judge.md): drawn, partly-drawn, not-drawn,
extra-change or question. The slots are the ones the construction's own judge fills
(judge.judge_slots: the phenomenon, the version's causal chain line, and the change list's description
of how the picture should look), except the blind readers' doubts: the blind reading is not a
criterion of this check, so one neutral line stands in that slot for every image and both checkers.
The images are the released ones, held to the hashes their packages record: the phenomena that passed
the release checks given, a withdrawn phenomenon left out, and the counts held to the released
dataset's.

  run      each checker once on every image. A record on file for the same image through the same
           reader with no check errors is kept (in place, or under attempts/ where the image was
           redrawn since and the records of the image replaced moved there), so a run started again
           resumes; a time limit stops starting calls after that many minutes and lets the calls under
           way finish. A refusal of the OpenAI key or its credit, which no wait lifts, stops the run
           (exit status 2); the check is never moved to another channel.
           -> <out>/<phen_id>/<candidate>-<checker>.json, the call records in <out>/<phen_id>/calls/
  summary  per checker the count of each verdict on real and on counterfactual images; the two
           checkers' agreement on the five verdicts and on drawn against the other four, with Cohen's
           kappa; every image either checker did not call drawn, with both verdicts and reasons
           -> <out>/summary.json
"""
from __future__ import annotations

import json
import shutil
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cosmos import ask, config, release
from cosmos.images import JPEG_QUALITY, jpeg
from cosmos.io import read_json, read_json_or_none, sha256_file, stamp, write_json
from cosmos.paths import PROMPTS_ROOT
from cosmos.prompts import load_prompt
from cosmos.providers import CHANNELS, openai_api
from cosmos.stats import kappa

from . import judge
from .instruction import runs_dir

# The first checker is the construction's own judge: Claude Opus 5.5 at high effort on the Anthropic API; the
# second is GPT-6.1 Sol at high effort on the OpenAI API.
CHECKERS = {"opus": {"id": "opus", "channel": "anthropic", "model": "claude-opus-5-5", "effort": "high"},
            "sol": {"id": "sol", "channel": "openai", "model": "gpt-6.1-sol", "effort": "high"}}
NO_DOUBTS = "None given."
# The released dataset: a count that differs stops the check.
TOTALS = {"phenomena": release.TOTALS["phenomena"], "real": release.TOTALS["real_images"],
          "counterfactual": release.TOTALS["counterfactual_images"], "images": release.TOTALS["images"]}


class Refused(Exception):
    """A refusal the run stops on: the API refusing the key or its credit."""


def refusing(call):
    """A channel's call with the refusals the run stops on raised as `Refused`."""
    def wrapped(*args, **kwargs):
        try:
            return call(*args, **kwargs)
        except openai_api.KeyRefused as exc:
            raise Refused(str(exc)[:500]) from exc
    return wrapped


def released(ws: Path, checks: list[Path]) -> list[dict]:
    """Every image of the phenomena the release checks name, one per live candidate, as its package
    records it."""
    out = []
    for f in checks:
        check = read_json(f)
        b = check["manifest"]["batch"]
        for phen, pkg in sorted(release.load_packages(ws, check).items()):
            real, images = release.real_candidate(pkg), {}
            for it in pkg["items"]:
                if images.setdefault(it["candidate_id"], it["image"]) != it["image"]:
                    raise SystemExit(f"{phen}/{it['candidate_id']}: the package gives this candidate two images")
            out += [{"phen_id": phen, "phenomenon_name_id": pkg["phenomenon_name_id"], "batch": b, "cid": c, "is_real": c == real,
                     "file": im["file"], "sha256": im["sha256"]} for c, im in sorted(images.items())]
    release.check_totals(len({i["phen_id"] for i in out}), sum(i["is_real"] for i in out), sum(not i["is_real"] for i in out))
    return out


def record_file(out: Path, img: dict, checker: str) -> Path:
    return out / img["phen_id"] / f"{img['cid']}-{checker}.json"


def done(out: Path, img: dict, checker: str) -> dict | None:
    """The checker's record of the image, when it is of this image, through this reader, with no check errors: the
    record in place, or one kept under <phen_id>/attempts/ (the image redrawn since, its records moved there)."""
    f = record_file(out, img, checker)
    for r in map(read_json_or_none, [f] + sorted(f.parent.glob(f"attempts/*/{f.name}"))):
        if r and not r["check_errors"] and r["image"]["sha256"] == img["sha256"] and r["reader"] == CHECKERS[checker]:
            return r
    return None


def author_accepted(out: Path, img: dict) -> dict | None:
    """The author's acceptance of the image over the check (<phen_id>/<candidate>-author.json, written beside the
    check's records, which stay as they were), when it is of this image."""
    r = read_json_or_none(out / img["phen_id"] / f"{img['cid']}-author.json")
    return r if r and r["image"]["sha256"] == img["sha256"] and r["verdict"] == "drawn" else None


def check_image(ws: Path, out: Path, img: dict, checker: str, commit: str = "") -> dict | None:
    """One checker's look at one released image -> <out>/<phen_id>/<candidate>-<checker>.json. None when the call
    failed outside the model after every wait: nothing is written, and the image is asked again on the next run."""
    if rec := done(out, img, checker):
        return rec
    reader, phen = CHECKERS[checker], img["phen_id"]
    src, base = ws / img["file"], runs_dir(ws) / phen / "working-base.png"
    if sha256_file(src) != img["sha256"]:
        raise SystemExit(f"{src}: not the image the package records")
    slots = {**judge.judge_slots(ws, phen, img["cid"]), "doubts": NO_DOUBTS}
    tmp = Path(tempfile.mkdtemp(prefix="cosmos-imagecheck-"))
    try:
        orig, edited = jpeg(base, tmp / "1.jpg"), jpeg(src, tmp / "2.jpg")    # neutral names, as the construction's judge
        sent = {"original": {"file": orig.name, "from": base.name, "from_sha256": sha256_file(base), "sha256": sha256_file(orig)},
                "edited": {"file": edited.name, "sha256": sha256_file(edited)}, "jpeg_quality": JPEG_QUALITY}
        payload, errors = ask.ask(out / phen, judge.STEP_JUDGE, judge.JUDGE_PROMPT, slots, [orig, edited], judge.judge_check,
                                  reader=reader, original_image=img["cid"], tag=checker)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if ask.transport_failed(errors):
        print(f"{phen}/{img['cid']} {checker}: FAILED {errors[0][:300]}", flush=True)
        return None
    prompt = load_prompt(judge.JUDGE_PROMPT)
    rec = {**{k: img[k] for k in ("phen_id", "phenomenon_name_id", "batch", "cid", "is_real")}, "checker": checker, "reader": reader,
           "prompt_file": judge.JUDGE_PROMPT.relative_to(PROMPTS_ROOT.parent).as_posix(),
           "prompt_version": prompt.version, "prompt_sha256": prompt.sha256(),
           "image": {"file": img["file"], "sha256": img["sha256"]}, "sent": sent, "slots": slots,
           "verdict": "" if errors else payload["verdict"], "reason": "" if errors else payload["reason"],
           "check_errors": errors, "pipeline_commit": commit, "checked": stamp()}
    write_json(record_file(out, img, checker), rec)
    return rec


def cmd_run(ws: Path, checks: list[Path], out: Path, checkers: list[str], only: list[str], workers: int, minutes: float = 0) -> int:
    images = [i for i in released(ws, checks) if not only or i["phen_id"] in only]
    jobs = [(i, c) for i in images for c in checkers if not done(out, i, c)]
    print(f"image check: {len(images)} images, checkers {checkers}; {len(jobs)} calls to make, {workers} at a time", flush=True)
    for ch in {CHECKERS[c]["channel"] for c in checkers}:
        CHANNELS[ch] = refusing(CHANNELS[ch])
    commit, deadline, refused = config.commit(), time.time() + 60 * minutes if minutes else float("inf"), []

    def one(job) -> str:
        img, c = job
        if refused or time.time() > deadline:
            return "not started"
        try:
            rec = check_image(ws, out, img, c, commit)
        except Refused as exc:
            refused.append(str(exc))
            print(f"{img['phen_id']}/{img['cid']} {c}: REFUSED, stopping: {exc}", flush=True)
            return "refused"
        if rec is None:
            return "failed"
        print(f"{img['phen_id']}/{img['cid']} {c}: {rec['verdict'] or 'check-failed'}: {rec['reason'][:140]}", flush=True)
        return rec["verdict"] or "check-failed"

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        tally = Counter(pool.map(one, jobs))
    left = sum(1 for i in images for c in checkers if not done(out, i, c))
    print(f"this run: {dict(tally)}; {left} calls left" + (f"; stopped on a refusal: {refused[0][:300]}" if refused else ""), flush=True)
    return 2 if refused else 0


def cmd_summary(ws: Path, checks: list[Path], out: Path) -> dict:
    images = released(ws, checks)
    recs = [(i, {c: done(out, i, c) for c in CHECKERS}) for i in images]
    side = lambda i: "real" if i["is_real"] else "counterfactual"   # noqa: E731
    verdicts = {c: {s: dict(Counter(r[c]["verdict"] if r[c] else "unchecked" for i, r in recs if side(i) == s).most_common())
                    for s in ("real", "counterfactual")} for c in CHECKERS}
    a, b = CHECKERS
    both = [(i, r[a]["verdict"], r[b]["verdict"]) for i, r in recs if r[a] and r[b]]
    agreement = {}
    for scope in ("all", "real", "counterfactual"):
        rows = [x for x in both if scope in ("all", side(x[0]))]
        for name, f in (("five verdicts", lambda v: v), ("drawn or not", lambda v: "drawn" if v == "drawn" else "not drawn")):
            va, vb = [f(x[1]) for x in rows], [f(x[2]) for x in rows]
            agree = sum(x == y for x, y in zip(va, vb))
            agreement[f"{name}|{scope}"] = {"n": len(rows), "agree": agree, "raw": round(agree / len(rows), 3) if rows else None,
                                            "kappa": kappa(va, vb)}
    confusion = {v: dict(Counter(y for _, x, y in both if x == v).most_common()) for v in judge.VERDICTS if any(x == v for _, x, _ in both)}
    not_drawn = [{**{k: i[k] for k in ("phen_id", "phenomenon_name_id", "batch", "cid", "is_real")},
                  **{c: {"verdict": r[c]["verdict"], "reason": r[c]["reason"]} if r[c] else None for c in CHECKERS}}
                 for i, r in recs if any(r[c] and r[c]["verdict"] != "drawn" for c in CHECKERS)]
    summary = {"made": stamp(), "prompt": judge.JUDGE_PROMPT.relative_to(PROMPTS_ROOT.parent).as_posix(),
               "prompt_version": load_prompt(judge.JUDGE_PROMPT).version, "checkers": CHECKERS, "doubts_slot": NO_DOUBTS,
               "released": TOTALS, "checked": {c: sum(1 for _, r in recs if r[c]) for c in CHECKERS}, "checked_by_both": len(both),
               "verdicts": verdicts, "agreement": agreement, "confusion": {"rows": a, "columns": b, "counts": confusion},
               "not_drawn_by_either": not_drawn,
               "unchecked": [f"{i['phen_id']}/{i['cid']}/{c}" for i, r in recs for c in CHECKERS if not r[c]]}
    write_json(out / "summary.json", summary)
    print(json.dumps({k: summary[k] for k in ("checked", "checked_by_both", "verdicts", "agreement")}, indent=1), flush=True)
    print(f"{len(not_drawn)} images not called drawn by at least one checker; {len(summary['unchecked'])} checks missing", flush=True)
    return summary
