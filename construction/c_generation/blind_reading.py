"""Step c, blind reading: every live image of a phenomenon is read blind by the reader pair the
phenomenon's original image was read with, exactly as round 1 of the image reading reads an original
image: the same prompt, questionnaire, grid and vote, the image under a neutral name and nothing
else. Code then asks which candidate of the phenomenon the read facts fit, on the whole-picture
questions the card predicts (the target and the paired manifestations), the way the change lists
compare a picture with the card (explains):

  ok            the image fits only its own candidate
  other         it fits another candidate (too)
  none          it fits no candidate
  unverifiable  a deciding question was not read alike by the two readers

-> image-construction/runs/<phen_id>/04-blind/<candidate>/facts.json and solver.json. A reading of an
image since replaced (a redraw put in place) moves into attempts/ and the image is read again.
Nothing is removed on this step: the marks go to the author.
"""
from __future__ import annotations

import shutil
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cosmos import ask
from cosmos.grid import draw_grid, grid_text
from cosmos.images import JPEG_QUALITY, jpeg
from cosmos.io import read_json, set_aside, stamp, write_json
from cosmos.paths import D_READ, F_PAIR, F_SCENE, PROMPTS_ROOT, Workspace

from construction.b_deduction.change_lists import explains, without_questions
from construction.b_deduction.common import UNCLEAR
from construction.b_deduction.image_reading import check_read_locate, vote
from construction.b_deduction.text_derivation import allowed, card_for_design, orient

from .judge import blind_dir, phenomena, live_images
from .instruction import run_dir

READING_PROMPT = PROMPTS_ROOT / "construction" / "b_deduction" / "prompt02-image-reading.md"


# ---------------------------------------------------------------- read


def read_current(ws: Path, phen: str, img: dict) -> bool:
    """Whether the image as it is now has been read (a reading of an image since replaced does not count)."""
    f = blind_dir(ws, phen) / img["cid"] / "facts.json"
    return f.exists() and read_json(f)["image"]["sha256"] == img["sha256"]


def read_image(ws: Path, phen: str, card: dict, readers: list[dict], img: dict) -> str:
    """Round 1 of the image reading on one edited image, into 04-blind/<candidate>/. Returns a short status."""
    bd = blind_dir(ws, phen)
    idir = bd / img["cid"]
    if (idir / "facts.json").exists() and read_json(idir / "facts.json")["image"]["sha256"] == img["sha256"]:
        return "read before"
    if idir.exists():                             # the reading of an image since replaced
        set_aside(idir, [f.name for f in idir.iterdir() if f.is_file() and f.name != "judge.json"])
    idir.mkdir(parents=True, exist_ok=True)
    src = jpeg(run_dir(ws, phen) / img["file"], idir / "image.jpg")
    grid = idir / "grid.jpg"
    cols, rows = draw_grid(src, grid)
    gtxt = grid_text(cols, rows)
    r1 = [q for q in card["phenomenon"]["questionnaire"] if q["kind"] in ("locate", "whole")]
    lines1 = "\n".join(f"{q['id']} | {q['kind']} | {q['question']} | "
                       + ("(answer with grid cells)" if q["kind"] == "locate" else " / ".join(q["options"])) for q in r1)
    tmp = Path(tempfile.mkdtemp(prefix="cosmos-read-"))
    src_n, grid_n = tmp / f"{img['sha256'][:16]}.jpg", tmp / "grid.jpg"     # neutral names: nothing tells which version
    shutil.copyfile(src, src_n)
    shutil.copyfile(grid, grid_n)

    def round1(reader):
        f = idir / f"round1-{reader['id']}.json"
        if f.exists():
            rec = read_json(f)
            return {} if rec["check_errors"] else {a["q"]: a for a in rec["payload"].get("answers") or []}
        payload, errors = ask.ask(bd, "read", READING_PROMPT, {"grid": gtxt, "questions": lines1}, [src_n, grid_n],
                                  lambda p: check_read_locate(p, r1, cols, rows), reader=reader,
                                  template="User Template locate", schema="read-locate", original_image=img["cid"], tag="blind")
        if ask.transport_failed(errors):
            raise RuntimeError(f"{phen}/{img['cid']}/{reader['id']}: {errors[0][:300]}")
        write_json(f, {"payload": payload, "check_errors": errors})
        return {} if errors else {a["q"]: a for a in payload.get("answers") or []}

    try:
        with ThreadPoolExecutor(max_workers=max(1, len(readers))) as pool:
            ans1 = dict(zip([r["id"] for r in readers], list(pool.map(round1, list(readers)))))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    facts = []
    for q in r1:                                  # the vote of the image reading, unchanged
        per = {rid: ans1[rid].get(q["id"]) for rid in ans1}
        if q["kind"] == "locate":
            counts = Counter()
            for a in per.values():
                for c in {x.upper() for x in (a or {}).get("cells") or []}:
                    counts[c] += 1
            cells = sorted((c for c, k in counts.items() if k == len(readers)), key=lambda c: (int(c[1:]), c[0]))
            facts.append({"id": q["id"], "q": q["id"], "kind": "locate", "serves": q["serves"], "question": q["question"],
                          "answer": cells, "answers": {rid: (a or {}).get("cells") for rid, a in per.items()}})
        else:
            ans, votes = vote([(a or {}).get("answer", "") for a in per.values()] + [""] * (len(readers) - len(per)))
            facts.append({"id": q["id"], "q": q["id"], "kind": "whole", "serves": q["serves"], "question": q["question"],
                          "answer": ans, "votes": votes, "answers": {rid: (a or {}).get("answer") for rid, a in per.items()}})
    failed = [r["id"] for r in readers if not ans1.get(r["id"])]
    write_json(idir / "facts.json", {"phen_id": phen, "candidate_id": img["cid"], "image": img, "jpeg_quality": JPEG_QUALITY,
                                     "grid": {"cols": cols, "rows": rows, "text": gtxt}, "readers": [r["id"] for r in readers],
                                     "failed_round1": failed, "facts": facts, "read": stamp()})
    unclear = sum(1 for f in facts if f["kind"] == "whole" and f["answer"] == UNCLEAR)
    return f"{len(facts)} facts, {unclear} whole unclear" + (f", readers failed: {failed}" if failed else "")


def classify(own: str, fits: dict[str, bool], unclear: list[str]) -> tuple[str, str]:
    e = sorted(c for c, v in fits.items() if v)
    if e == [own]:
        return "ok", "only its own candidate fits it"
    if not e:
        return "none", "no candidate fits it"
    if own not in e:
        return "other", f"fits {', '.join(e)}, not its own candidate"
    if unclear:
        return "unverifiable", f"fits {', '.join(e)}; judged questions not read alike: {', '.join(unclear)}"
    return "other", f"fits {', '.join(e)} (every target fact read)"


def solve(ws: Path, phen: str) -> list[dict]:
    """Which candidates the read facts of each image fit, on the whole-picture questions the card predicts
    (the target and the paired manifestations, less those set aside on the original image); written per image."""
    rows = []
    for img in live_images(ws, phen):
        if not read_current(ws, phen, img):
            continue
        row = solve_one(ws, phen, img, blind_dir(ws, phen) / img["cid"] / "facts.json")
        write_json(blind_dir(ws, phen) / img["cid"] / "solver.json", row)
        rows.append(row)
    return rows


def solve_one(ws: Path, phen: str, img: dict, f: Path) -> dict:
    """The class of one image's read facts (f), as solve works it out."""
    card = read_json(Workspace(ws).run(phen) / F_SCENE)
    ph = card["phenomenon"]
    cardv = {**orient(card_for_design({"payload": {k: v for k, v in ph.items() if k != "derived"}, "derived": ph["derived"]}),
                      card["reading"].get("x_high_side", "")), "_questionnaire": ph["questionnaire"]}
    menu = {m["id"]: m for m in cardv["menu"]}
    cands = card["candidates"]
    aside = card["traces"].get("set_aside") or []
    asked = {e["q"] for m in ph["menu"] for e in m.get("predicted") or []}
    target = [q["id"] for q in ph["questionnaire"] if q["id"] in asked and q["id"] not in aside]
    fx = read_json(f)
    facts = {x["id"]: x for x in fx["facts"]}
    own = next(c for c in cands if c["id"] == img["cid"])
    fits = {c["id"]: explains(menu[c["menu_id"]], without_questions(fx, aside)) for c in cands}
    unclear = [q for q in target if facts.get(q, {}).get("answer") == UNCLEAR]
    cls, why = classify(img["cid"], fits, unclear)
    allowed_own = allowed(menu[own["menu_id"]])
    per_q = [{"q": q, "question": facts.get(q, {}).get("question", ""), "read": facts.get(q, {}).get("answer"),
              "answers": facts.get(q, {}).get("answers"), "allowed": sorted(allowed_own.get(q, set()))} for q in target]
    return {"phen_id": phen, "cid": img["cid"], "is_real": img["is_real"], "class": cls, "why": why, "fits": fits,
            "doubts": [t for t in per_q if t["read"] == UNCLEAR or t["read"] not in t["allowed"]], "target": per_q,
            "failed_readers": fx["failed_round1"]}


def cmd_read(ws: Path, only: list[str], workers: int) -> None:
    jobs = []
    for phen in phenomena(ws, only):
        card = read_json(Workspace(ws).run(phen) / F_SCENE)
        readers = read_json(Workspace(ws).run(phen) / D_READ / F_PAIR)["readers"]
        jobs += [(phen, card, readers, img) for img in live_images(ws, phen)]
    todo = [j for j in jobs if not read_current(ws, j[0], j[3])]
    print(f"blind read: {len(jobs)} images, {len(todo)} to read, {workers} at a time", flush=True)

    def one(j):
        phen, card, readers, img = j
        try:
            print(f"{phen}/{img['cid']}: {read_image(ws, phen, card, readers, img)}", flush=True)
        except Exception as exc:                 # read again on the next run
            print(f"{phen}/{img['cid']}: FAILED {exc!r}"[:600], flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, todo))
    rows = [r for phen in phenomena(ws, only) for r in solve(ws, phen)]
    print("classes: " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(r["class"] for r in rows).items())), flush=True)
