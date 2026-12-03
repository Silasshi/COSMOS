"""Image reading: two readers from two model providers, blind to each other.

Round 1 asks the locate and whole-picture questions of the card; round 2 asks the per-cell questions on
the voted cells with enlarged crops; the sentences of the source description are labelled. An answer is
a fact only when every reader gives it.
"""

from __future__ import annotations

import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cosmos import config
from cosmos.io import iso, need, read_json, write_json
from cosmos.schema import I, S, arr, enum, obj, register
from cosmos.ask import ask
from cosmos.records import run_by
from cosmos.grid import crop_cell, draw_grid, grid_shape, grid_text, parse_cell
from cosmos.paths import D_READ, F_PAIR
from cosmos.canonical import canonical

from .common import Call, PROMPTS, CROP_CELLS_PER_CALL, READER_PAIRS, SENT_LABELS, UNCLEAR, load_card, norm, step_dir
from .screening import original_image_path, screening_record

register("read-locate", obj({"answers": arr(obj({"q": S, "cells": arr(S), "answer": S}))}))
register("read-cells", obj({"answers": arr(obj({"q": S, "cell": S, "answer": S}))}))
register("sources", obj({"labels": arr(obj({"n": I, "label": enum(*SENT_LABELS)}))}))



def vote(answers: list[str]) -> tuple[str, str]:
    """The readers' normalised answers: a fact only when every reader gives the same answer; a
    disagreement or a missing answer is unclear."""
    counts = Counter(a for a in (norm(x) for x in answers) if a)
    n = len(answers)
    if not counts:
        return UNCLEAR, f"0/{n}"
    best, k = counts.most_common(1)[0]
    if k == n and best != UNCLEAR:
        return best, f"{k}/{n}"
    return UNCLEAR, f"{k}/{n}"


def check_read_locate(p: dict, qs: list[dict], cols: int, rows: int) -> list[str]:
    errs = []
    got = [a.get("q") for a in p.get("answers") or []]
    want = [q["id"] for q in qs]
    if sorted(got) != sorted(want):
        errs.append(f"answer every question exactly once: {want}")
    by = {q["id"]: q for q in qs}
    for a in p.get("answers") or []:
        q = by.get(a.get("q"))
        if not q:
            continue
        if q["kind"] == "locate":
            bad = [c for c in a.get("cells") or [] if parse_cell(c, cols, rows) is None]
            if bad:
                errs.append(f"{q['id']}: cells outside the grid {bad}")
        elif norm(a.get("answer")) not in [norm(o) for o in q["options"]]:
            errs.append(f"{q['id']}: answer must be one of {q['options']}")
    return errs


def check_read_cells(p: dict, pairs: list[tuple[str, str]], opts: dict[str, list[str]]) -> list[str]:
    errs = []
    got = [(a.get("q"), (a.get("cell") or "").upper()) for a in p.get("answers") or []]
    if sorted(got) != sorted(pairs):
        errs.append("answer every listed question and cell exactly once: " + ", ".join(f"{q}@{c}" for q, c in pairs))
    for a in p.get("answers") or []:
        o = opts.get(a.get("q"))
        if o and norm(a.get("answer")) not in [norm(x) for x in o]:
            errs.append(f"{a.get('q')}@{a.get('cell')}: answer must be one of {o}")
    return errs


def split_sentences(text: str) -> list[str]:
    text = canonical(text or "").strip()
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])", text)
    return [s.strip() for s in parts if s.strip()]


def check_sources(p: dict, n: int) -> list[str]:
    got = sorted(e.get("n") for e in p.get("labels") or [])
    errs = [] if got == list(range(1, n + 1)) else [f"label every sentence 1..{n} exactly once"]
    errs += [f"sentence {e.get('n')}: label not in the closed set" for e in p.get("labels") or [] if e.get("label") not in SENT_LABELS]
    return errs


def x_ambiguous_cells(qs: list[dict], voted_cells: dict[str, list[str]]) -> list[str]:
    """Cells voted into locate questions of two different classes of x. Their x is uncertain, so
    their per-cell facts are no evidence about how y depends on x."""
    classes = {}
    for q in qs:
        if q["kind"] == "locate" and q.get("serves") == "x-value":
            for c in voted_cells.get(q["id"], []):
                classes.setdefault(c, set()).add(norm(q.get("x_class")))
    return sorted((c for c, s in classes.items() if len(s) > 1), key=lambda c: (int(c[1:]), c[0]))


def _parallel(fn, items):
    with ThreadPoolExecutor(max_workers=max(1, len(items))) as pool:
        return list(pool.map(fn, items))


def reader_pair(d: Path) -> str:
    """The reader pair of a phenomenon (a READER_PAIRS key): the one on record (D_READ/F_PAIR,
    written at its first reading), else the one its first reading takes now."""
    rec = d / D_READ / F_PAIR
    if rec.exists():
        return read_json(rec)["pair"]
    return "claude+gpt"


READ_PROMPT = PROMPTS / "prompt02-image-reading.md"
SOURCES_PROMPT = PROMPTS / "caption-sentences.md"


def round1_questions(qs: list[dict]) -> list[dict]:
    """The questions of round 1: the locate and whole-picture questions of the card."""
    return [q for q in qs if q["kind"] in ("locate", "whole")]


def round1_lines(r1: list[dict]) -> str:
    return "\n".join(f"{q['id']} | {q['kind']} | {q['question']} | "
                     + ("(answer with grid cells)" if q["kind"] == "locate" else " / ".join(q["options"])) for q in r1)


def round2_pairs(qs: list[dict], voted_cells: dict[str, list[str]]) -> list[tuple[str, str]]:
    """(question, cell) of every per-cell question on the cells voted for the locate question it names."""
    return [(q["id"], c) for q in qs if q["kind"] == "per-cell" for c in voted_cells.get(q["of"], [])]


def round2_chunks(pairs: list[tuple[str, str]]) -> list[list[str]]:
    """The cells of round 2, CROP_CELLS_PER_CALL to a call."""
    order = list(dict.fromkeys(c for _, c in pairs))
    return [order[i : i + CROP_CELLS_PER_CALL] for i in range(0, len(order), CROP_CELLS_PER_CALL)]


def round2_lines(ps: list[tuple[str, str]], qby: dict[str, dict]) -> str:
    return "\n".join(f"{q} | {c} | {qby[q]['question']} | {' / '.join(qby[q]['options'])}" for q, c in ps)


def sentence_lines(sents: list[str]) -> str:
    return "\n".join(f"{i} | {s}" for i, s in enumerate(sents, 1))


def read_calls(ws: Path, d: Path, row: dict, args) -> list[Call]:
    """The model calls of the reading of one image (args.original image), filled and not sent. Round 1 and the
    caption labels need only the card and the pool; round 2 is rendered from the voted cells of the image's
    stored reading (facts.json) and is left out when there is none."""
    from PIL import Image

    qs = load_card(d)["payload"]["questionnaire"]
    qby = {q["id"]: q for q in qs}
    pid = args.original_image
    stored = d / D_READ / pid / "facts.json"
    fx = read_json(stored) if stored.exists() else None
    if fx:
        gtxt = fx["grid"]["text"]
    else:
        with Image.open(original_image_path(d, pid)) as im:
            gtxt = grid_text(*grid_shape(*im.size))
    calls = [Call("read round1", READ_PROMPT, "User Template locate", {"grid": gtxt, "questions": round1_lines(round1_questions(qs))})]
    if fx:
        voted = {f["q"]: f["answer"] for f in fx["facts"] if f["kind"] == "locate"}
        pairs = round2_pairs(qs, voted)
        for ci, chunk in enumerate(round2_chunks(pairs), 1):
            ps = [(q, c) for q, c in pairs if c in chunk]
            calls.append(Call(f"read round2-{ci}", READ_PROMPT, "User Template cells", {"grid": gtxt, "questions": round2_lines(ps, qby)}))
    sents = split_sentences(screening_record(d, pid)["candidate"].get("description") or "")
    if sents:
        calls.append(Call("sources", SOURCES_PROMPT, "User Template", {"sentences": sentence_lines(sents)}))
    return calls


def cmd_read(args) -> None:
    """Round 1 (locate and whole-picture questions), vote per cell, round 2 (per-cell questions on
    the voted cells, with crops), vote per question and cell; then the caption sentence labels.
    Every original image of the phenomenon is read by the pair its first reading took (reader_pair)."""
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    card = load_card(d)["payload"]
    pid = args.original_image
    rec = screening_record(d, pid)
    src = original_image_path(d, pid)
    rdir = d / D_READ / pid
    if (rdir / "facts.json").exists() and not args.redo:
        print(f"already read -> {rdir / 'facts.json'}")
        return
    pair_file = d / D_READ / F_PAIR
    if not pair_file.exists():
        if any((d / D_READ).glob("*/facts.json")):
            sys.exit(f"{d / D_READ} holds readings with no reader pair on record; a phenomenon is read by one pair throughout")
        pair = reader_pair(d)
        write_json(pair_file, {"pair": pair, "readers": list(READER_PAIRS[pair]), "chosen": iso(time.time()), "first_original_image": pid,
                               "run_by": run_by()})
    pair_rec = read_json(pair_file)
    pair, readers = pair_rec["pair"], tuple(pair_rec["readers"])
    grid = rdir / "grid.jpg"
    cols, rows = draw_grid(src, grid)
    gtxt = grid_text(cols, rows)
    qs = card["questionnaire"]
    qby = {q["id"]: q for q in qs}
    r1 = round1_questions(qs)
    lines1 = round1_lines(r1)
    prompt = READ_PROMPT

    def round1(reader):
        payload, errors = ask(d, "read", prompt, {"grid": gtxt, "questions": lines1}, [src, grid],
                              lambda p: check_read_locate(p, r1, cols, rows), reader=reader, template="User Template locate",
                              schema="read-locate", original_image=pid, tag="round1")
        write_json(rdir / f"round1-{reader['id']}.json", {"payload": payload, "check_errors": errors})
        return {} if errors else {a["q"]: a for a in payload.get("answers") or []}

    ans1 = dict(zip([r["id"] for r in readers], _parallel(round1, list(readers))))
    facts, voted_cells = [], {}
    for q in r1:
        per = {rid: ans1[rid].get(q["id"]) for rid in ans1}
        if q["kind"] == "locate":
            counts = Counter()
            for a in per.values():
                for c in {x.upper() for x in (a or {}).get("cells") or []}:
                    counts[c] += 1
            cells = sorted((c for c, k in counts.items() if k == len(readers)), key=lambda c: (int(c[1:]), c[0]))
            voted_cells[q["id"]] = cells
            facts.append({"id": q["id"], "q": q["id"], "kind": "locate", "serves": q["serves"], "question": q["question"],
                          "answer": cells, "votes": {c: counts[c] for c in cells},
                          "answers": {rid: (a or {}).get("cells") for rid, a in per.items()}})
        else:
            ans, votes = vote([(a or {}).get("answer", "") for a in per.values()] + [""] * (len(readers) - len(per)))
            facts.append({"id": q["id"], "q": q["id"], "kind": "whole", "serves": q["serves"], "question": q["question"],
                          "answer": ans, "votes": votes, "answers": {rid: (a or {}).get("answer") for rid, a in per.items()}})
    two_class = x_ambiguous_cells(qs, voted_cells)
    pairs = round2_pairs(qs, voted_cells)
    if pairs:
        for c in dict.fromkeys(c for _, c in pairs):
            crop_cell(src, c, cols, rows, rdir / "crops" / f"{c}.jpg")
        chunks = round2_chunks(pairs)
        opts = {q["id"]: q["options"] for q in qs if q["kind"] == "per-cell"}

        def round2(reader):
            got = {}
            for ci, chunk in enumerate(chunks, 1):
                ps = [(q, c) for q, c in pairs if c in chunk]
                lines = round2_lines(ps, qby)
                imgs = [grid] + [rdir / "crops" / f"{c}.jpg" for c in chunk]
                payload, errors = ask(d, "read", prompt, {"grid": gtxt, "questions": lines}, imgs,
                                      lambda p, ps=ps: check_read_cells(p, ps, opts), reader=reader, template="User Template cells",
                                      schema="read-cells", original_image=pid, tag=f"round2-{ci}")
                write_json(rdir / f"round2-{ci}-{reader['id']}.json", {"payload": payload, "check_errors": errors})
                if not errors:
                    got.update({(a["q"], a["cell"].upper()): a["answer"] for a in payload.get("answers") or []})
            return got

        ans2 = dict(zip([r["id"] for r in readers], _parallel(round2, list(readers))))
        for q, c in pairs:
            per = {rid: ans2[rid].get((q, c), "") for rid in ans2}
            ans, votes = vote(list(per.values()))
            facts.append({"id": f"{q}@{c}", "q": q, "cell": c, "kind": "per-cell", "serves": qby[q]["serves"],
                          "question": qby[q]["question"], "answer": ans, "votes": votes, "answers": per,
                          "x_ambiguous": c in two_class})
    desc = rec["candidate"].get("description") or ""
    sents = split_sentences(desc)
    sentences = []
    if sents:
        lines = sentence_lines(sents)

        def label(reader):
            payload, errors = ask(d, "sources", SOURCES_PROMPT, {"sentences": lines}, [],
                                  lambda p: check_sources(p, len(sents)), reader=reader, schema="sources", original_image=pid)
            return {} if errors else {e["n"]: e["label"] for e in payload.get("labels") or []}

        labs = dict(zip([r["id"] for r in readers], _parallel(label, list(readers))))
        for i, s in enumerate(sents, 1):
            per = {rid: labs[rid].get(i, "") for rid in labs}
            lab, votes = vote(list(per.values()))
            sentences.append({"n": i, "text": s, "label": lab if lab in SENT_LABELS else "other", "votes": votes, "labels": per})
    failed = [r["id"] for r in readers if not ans1.get(r["id"])]
    write_json(rdir / "facts.json", {"original_image": pid, "grid": {"cols": cols, "rows": rows, "text": gtxt}, "pair": pair,
                                     "readers": [r["id"] for r in readers], "failed_round1": failed, "x_ambiguous_cells": two_class, "facts": facts, "sentences": sentences})
    unclear = sum(1 for f in facts if f["kind"] != "locate" and f["answer"] == UNCLEAR)
    print(f"read {pid}: {len(facts)} facts ({unclear} unclear), {len(sentences)} caption sentences -> {rdir / 'facts.json'}"
          + (f"  readers failed round 1: {failed}" if failed else ""))


def load_facts(d: Path, pid: str) -> dict:
    return need(d / D_READ / pid / "facts.json", f"reading of {pid}")


def fact_index(fx: dict) -> dict[str, dict]:
    return {f["id"]: f for f in fx["facts"]}


def usable_fact(f: dict | None) -> bool:
    """A fact the design may use: a locate fact, or an answer the readers agreed on in a cell whose
    x is certain."""
    return bool(f) and (f["kind"] == "locate" or (f["answer"] != UNCLEAR and not f.get("x_ambiguous")))


def shown_facts(fx: dict) -> list[dict]:
    """The facts the design steps are shown: all but the per-cell facts of cells whose x is uncertain."""
    return [f for f in fx["facts"] if not f.get("x_ambiguous")]


def fact_lines(fx: dict, with_votes: bool = True) -> str:
    out = []
    for f in shown_facts(fx):
        ans = ", ".join(f["answer"]) if f["kind"] == "locate" else f["answer"]
        if f["kind"] == "locate" and not f["answer"]:
            ans = "(no cell)"
        vv = (" | " + (" ".join(f"{c}:{k}" for c, k in f["votes"].items()) if f["kind"] == "locate" else f["votes"])) if with_votes else ""
        out.append(f"{f['id']} | {f['kind']} | {f['serves']} | {f['question']} | {ans}{vv}")
    return "\n".join(out)
