"""The data of the page on which the author goes through every phenomenon before evaluation: one record per
phenomenon whose questions are assembled, in discipline and name order.

A record holds the phenomenon and its discipline; the law in one plain sentence (the image review's); the image
review's side-by-side sheet, copied as a JPEG; each version in the sheet's order, with its causal-chain line,
whether the image review accepted it (and if not, whether the person or the author held it, or the author
accepted it against the person's answer) and, for an accepted one, the gold of its three questions with the
option it names; whether a person reviewed the images at all, and the person's comment; the batch whose release
list names it, if any, or why the phenomenon is deferred (its latest "deferred" event); and the full text of the
three questions, the same for every image of the phenomenon. For each accepted version, the checks' marks when
they have run: the VLM judge's verdict and reason, and the blind reading's class.

Writes <workspace>/question-design/review-page/phenomena.json and sheets/<phen_id>.jpg (a sheet already copied is
left as it is), and the sheets again as packs/pack-NN.json, each {phen_id: data URI} of up to PACK_BYTES in
phenomenon order, named in each record, so that a page can read its sheets from a few files.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
from pathlib import Path

from cosmos.io import read_json
from cosmos.paths import F_PHENOMENON, Workspace

from . import image_review as ir

SHEET_WIDTH, SHEET_QUALITY = 1400, 82
PACK_BYTES = 12_000_000
QUESTION_NAMES = {"anomaly": "Anomaly Detection", "law": "Law Detection", "form": "Form Detection"}
QUESTIONS = tuple(QUESTION_NAMES)


def out_dir(ws: Path) -> Path:
    return Workspace(ws).root / "question-design" / "review-page"


def options(text: str) -> dict[str, str]:
    """The lettered options of a question text."""
    block = text.split("\nOptions:\n", 1)[1].split("\n\n", 1)[0]
    return dict(re.match(r"([A-G])\. (.*)", line).groups() for line in block.splitlines())


def redraws(ws: Path, phen: str) -> dict[str, dict]:
    """The redraw loop's results of the phenomenon, by candidate."""
    return {f.parent.name: read_json(f) for f in sorted((ir.run_dir(ws, phen) / "05-redraw").glob("*/result.json"))}


def sheet(ws: Path, phen: str, into: Path) -> str:
    """The side-by-side sheet copied as a JPEG of SHEET_WIDTH: the image review's or, when a version was drawn
    again and passed, one with that redraw in its place, named so."""
    from PIL import Image

    d = ir.run_dir(ws, phen)
    done = {cid: r for cid, r in redraws(ws, phen).items() if r["state"] == "passed"}
    current = {v["candidate_id"]: v["image"]["file"] for v in read_json(d / "03-review.json")["variants"] if v["state"] == "live"}
    panel_list = [(ir.ORIGINAL, "working-base.png")]
    for v in ir.versions(ws, phen):
        cid, redrawn = v["candidate_id"], v["candidate_id"] in done
        file = done[cid]["image"]["file"] if redrawn and not done[cid].get("promoted") else current.get(cid, v["choices"][0]["file"])
        panel_list.append((ir.LABEL.format(v=v["v"]) + (" (redrawn)" if redrawn else ""), file))
    src = d / ir.sheet(d, panel_list)
    out = into / f"{phen}.jpg"
    if not out.exists() or src.stat().st_mtime > out.stat().st_mtime:
        with Image.open(src) as im:
            im = im.convert("RGB")
            if im.width > SHEET_WIDTH:
                im = im.resize((SHEET_WIDTH, round(im.height * SHEET_WIDTH / im.width)), Image.LANCZOS)
            out.parent.mkdir(parents=True, exist_ok=True)
            im.save(out, "JPEG", quality=SHEET_QUALITY, optimize=True)
    return out.name


def redraw_note(r: dict | None) -> dict | None:
    """What the page says about a version's redraw: its state, the rounds, and the last look's verdict and reason."""
    if not r:
        return None
    last = r["image"] if r["state"] == "passed" else next((lk for rr in reversed(r["rounds"]) for lk in reversed(rr["judgements"]) if lk.get("verdict")), {})
    return {"state": r["state"], "rounds": len(r["rounds"]), "verdict": last.get("verdict", ""), "reason": last.get("reason", ""),
            "promoted": bool(r.get("promoted"))}


def record(ws: Path, phen: str, into: Path) -> dict | None:
    wsp = Workspace(ws)
    phenomenon = read_json(wsp.question_runs / phen / F_PHENOMENON)
    if phenomenon["state"] != "assembled":
        return None
    d = ir.run_dir(ws, phen)
    card = read_json(wsp.run(phen) / "scene-card.json")
    cands = {c["id"]: c for c in card["candidates"]}
    law = read_json(d / "03-review-law.json")["payload"]
    lines = {v["id"]: v for v in read_json(d / "03-causal-chain.json")["payload"]["versions"]}
    rv = read_json(d / "03-review.json")
    states = {v["candidate_id"]: v for v in rv["variants"]}
    rd = redraws(ws, phen)
    opts = {q: options(phenomenon["text"][q]) for q in QUESTIONS}
    versions = []
    for v in ir.versions(ws, phen):
        cid, st = v["candidate_id"], states[v["candidate_id"]]
        b = d / "04-blind" / cid
        look = read_json(b / "judge.json") if (b / "judge.json").exists() else {}
        blind = read_json(b / "solver.json")["class"] if (b / "solver.json").exists() else ""
        gold = phenomenon["gold"].get(cid) if st["state"] == "live" else None
        versions.append({"n": v["v"], "id": cid, "real": cands[cid]["is_real"], "subtype": cands[cid]["subtype"],
                         "form": cands[cid]["form"], "line": lines[cid]["en"],
                         "state": st["state"], "held_by": "" if st["state"] == "live" else
                         "author" if st.get("held_by_author") else "reviewer",
                         "held_why": st.get("held_by_author", ""),
                         "overruled": st.get("accepted_by_author", "") if st.get("verdict") == "fails" else "",
                         "gold": {q: {"letter": gold[q], "option": opts[q][gold[q]]} for q in QUESTIONS} if gold else None,
                         "check": {"verdict": look.get("verdict", ""), "reason": look.get("reason", ""), "blind": blind},
                         "redraw": redraw_note(rd.get(cid))})
    ev = wsp.events(phen)
    deferred = [e for e in (json.loads(x) for x in ev.read_text(encoding="utf-8").splitlines() if x.strip())
                if e.get("event") == "deferred"] if ev.exists() else []
    return {"phen_id": phen, "phenomenon_name_id": phenomenon["phenomenon_name_id"], "phenomenon": card["pair"]["phenomenon"],
            "deferred": deferred[-1]["what"] if deferred else "",
            "discipline": card["pair"]["discipline"], "law": law["en"],
            "reviewed_by": "" if rv.get("accepted_by_author") else rv.get("reviewer", ""),
            "reviewer_comment": rv.get("comment") or "",
            "sheet": sheet(ws, phen, into / "sheets"), "versions": versions, "items": len(phenomenon["items"]),
            "questions": [{"key": q, "name": QUESTION_NAMES[q], "text": phenomenon["text"][q]} for q in QUESTIONS]}


def pack(into: Path, recs: list[dict]) -> int:
    """The sheets as packs of data URIs, in the records' order; each record names its pack. Returns the number of
    packs; the packs of an earlier build are replaced."""
    d = into / "packs"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    packs, cur, size = [], {}, 0
    for r in recs:
        uri = "data:image/jpeg;base64," + base64.b64encode((into / "sheets" / r["sheet"]).read_bytes()).decode("ascii")
        if cur and size + len(uri) > PACK_BYTES:
            packs.append(cur)
            cur, size = {}, 0
        cur[r["phen_id"]], size = uri, size + len(uri)
        r["pack"] = f"packs/pack-{len(packs) + 1:02d}.json"
    packs.append(cur)
    for i, p in enumerate(packs, 1):
        (d / f"pack-{i:02d}.json").write_text(json.dumps(p, separators=(",", ":")), encoding="utf-8", newline="\n")
    return len(packs)


def build(ws: Path) -> list[dict]:
    from construction.d_questions import release_lists

    into = out_dir(ws)
    batch = {r["phen_id"]: b["batch"] for f in release_lists.out_dir(ws).glob("batch-*.json") for b in [read_json(f)] for r in b["phenomena"]}
    recs = [r for r in (record(ws, f.parent.name, into) for f in sorted(Workspace(ws).question_runs.glob(f"*/{F_PHENOMENON}"))) if r]
    for r in recs:
        r["batch"] = batch.get(r["phen_id"], 0)
    recs.sort(key=lambda r: (r["discipline"], r["phenomenon"].lower()))
    into.mkdir(parents=True, exist_ok=True)
    n = pack(into, recs)
    (into / "phenomena.json").write_text(json.dumps(recs, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    print(f"{len(recs)} phenomena -> {into / 'phenomena.json'}; sheets in {n} packs", flush=True)
    return recs
