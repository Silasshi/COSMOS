"""Assembly: the phenomenon's package (07-phenomenon.json), mechanically and with no model call, and the author's
decisions that change what is assembled.

  assemble        the phenomenon's text, the option order from its seed, the gold of every candidate, one item
                  per accepted image and question type, and every machine check
  run             the three steps for every phenomenon whose image review is read back and accepted; each step
                  is skipped where its output exists, unless redo (the images changed)
  drop-option     the author drops a form option: a candidate with no accepted image whose statement would
                  also be true of an image; the steps read the design record without it
  waive           the author waives the form statements' length check for a phenomenon
  revise-context  the author revises or removes sentences of the reviewed context that an audit found to
                  contradict an image, or to leave the real image unexplained by the real laws; the images,
                  the distractor laws and the options stay and the change is a new revision of the change record

The author's decisions are appended to the phenomenon's events.jsonl, and every step reads them there. A step that
is run again moves its earlier output into attempts/<n>/ first.
"""

from __future__ import annotations

import json
from pathlib import Path

from cosmos.io import need, read_json, retire, sha256_file, sha256_text, stamp, write_json
from cosmos.mdblocks import SLOT_RE

from . import common as c
from .common import (ABSTAIN, DELIVERY, DROPPED, F_CHANGES, F_DISTRACTORS, F_OPTIONS, LETTERS, QUESTIONS, REVISED, WAIVABLE, WAIVED,
                     contains, law_option, name_forms, order)
from .distractors import cmd_distractors, sentence_checks
from .options import cmd_options, options_check

F_PHENOMENON = c.F_PHENOMENON


# ---------------------------------------------------------------- the author's decisions


def cmd_drop_option(ws: Path, phen_id: str, candidate: str, by: str, why: str) -> None:
    card = c.load_design(ws, phen_id)
    cand = next((x for x in card["candidates"] if x["id"] == candidate), None)
    if cand is None or cand["is_real"]:
        raise SystemExit(f"{phen_id}: {candidate} is not a counterfactual candidate of the card")
    if candidate in c.review(ws, phen_id, card)["live"]:
        raise SystemExit(f"{phen_id}: {candidate} has an accepted image; hold the image first")
    c.record_author(ws, phen_id, {"who": by, "event": DROPPED, "candidate_id": candidate,
                                  "what": f"{candidate} ({cand['subtype']}, {cand['form']}) is no longer a form option", "why": why})
    print(f"{phen_id}: {candidate} dropped from the form options; run options and assemble again with --redo", flush=True)


def cmd_waive(ws: Path, phen_id: str, check: str, by: str, why: str) -> None:
    if check not in WAIVABLE:
        raise SystemExit(f"{check}: only {sorted(WAIVABLE)} can be waived")
    c.record_author(ws, phen_id, {"who": by, "event": WAIVED, "check": check, "what": f"check {check} waived for this phenomenon", "why": why})
    print(f"{phen_id}: check {check} waived; run options and assemble again with --redo", flush=True)


def cmd_revise_context(ws: Path, phen_id: str, changes: list[dict], by: str, why: str) -> dict:
    """The author revises or removes sentences of the reviewed context. Each change names a sentence of the
    context as it stands; a revised sentence passes the checks a sentence of the distractor step passes, and no
    distractor law may be named by the context afterwards. The distractor step's output gets the new context and
    a new revision of the change record; the distractor laws are untouched, and the options written for them
    are kept where their phrases still pass their check on the revised context."""
    d = c.run_dir(ws, phen_id)
    dis = need(d / F_DISTRACTORS, "the distractors and the reviewed context (step distractors)")
    if dis["state"] != "done":
        raise SystemExit(f"{phen_id}: step distractors ended {dis['state']}; no context to revise")
    if dis["card_sha256"] != sha256_file(c.card_file(ws, phen_id)):
        raise SystemExit(f"{phen_id}: the scene card changed since the context was reviewed; run distractors again")
    card, fz = c.load_card(ws, phen_id), c.frozen()
    real = {x["id"] for x in card["candidates"] if x["is_real"]}
    protects, wording = sentence_checks(card, [i["candidate_id"] for i in dis["images"] if i["candidate_id"] not in real], fz)
    now = {k["id"]: k for k in dis["context"]}
    errs, entries = [], []
    if not changes or len({x.get("id") for x in changes}) != len(changes):
        errs.append("the changes must name at least one sentence, each once")
    for ch in changes:
        tag, action = f"context {ch.get('id')}", ch.get("action")
        if ch.get("id") not in now or action not in ("revise", "remove"):
            errs.append(f"{tag}: not a sentence of the context {sorted(now)}, or its action is neither revise nor remove")
            continue
        if not (ch.get("reason") or "").strip():
            errs.append(f"{tag}: a change needs a reason")
        text = (ch.get("text") or "").strip() if action == "revise" else ""
        if action == "revise":
            if not text or text == now[ch["id"]]["text"]:
                errs.append(f"{tag}: a revise needs a new text")
            errs += wording(tag, text) + protects(tag, ch.get("protects") or [])
        entries.append({"id": ch["id"], "action": action, "before": now[ch["id"]]["text"], "after": text, "reason": ch.get("reason", ""),
                        "protects": (ch.get("protects") or []) if action == "revise" else []})
    by_id = {e["id"]: e for e in entries}
    ctx = [{**k, "text": by_id[k["id"]]["after"], "protects": by_id[k["id"]]["protects"]} if k["id"] in by_id else k
           for k in dis["context"] if by_id.get(k["id"], {}).get("action") != "remove"]
    if not ctx:
        errs.append("no sentence would be left")
    whole = " ".join(k["text"] for k in ctx)
    ds = dis["payload"]["distractors"]
    errs += [f"{x['id']}: its name {x['law_name']!r} appears in the context" for x in ds
             if any(contains(whole, n) for n in name_forms(x["law_name"]))]
    if errs:
        raise SystemExit(f"{phen_id}: the revision is refused: " + "; ".join(errs))
    revision, at = len(c.change_log(d)) + 1, stamp()
    opt = read_json(d / F_OPTIONS) if (d / F_OPTIONS).exists() else None
    opt_errs = (["the options were not written"] if opt is None or opt["state"] != "done" else
                options_check(card, [x["id"] for x in ds], fz, c.scene_words(card, ctx, fz["stop"]))(opt["payload"]))
    retire(d, F_DISTRACTORS, *([] if opt_errs else [F_OPTIONS]))
    write_json(d / F_DISTRACTORS, {**dis, "context": ctx, "card_revision": revision, "revised": at})
    if not opt_errs:
        write_json(d / F_OPTIONS, {**opt, "distractors_sha256": sha256_file(d / F_DISTRACTORS), "kept_at_revision": revision})
    entry = {"revision": revision, "step": "the author's revision of the context", "who": by, "why": why, "at": at,
             "card_sha256": dis["card_sha256"], "context_sha256": sha256_text(c.context_block(fz, ctx)), "images_touched": False,
             "changes": entries}
    with (d / F_CHANGES).open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    c.record_author(ws, phen_id, {"who": by, "event": REVISED, "revision": revision,
                                  "what": "; ".join(f"{e['id']} {e['action']}d" for e in entries) + f" (card revision {revision})", "why": why})
    print(f"{phen_id}: context revised, card revision {revision}; " + (
        "the options are kept; run assemble again with --redo" if not opt_errs else
        f"run options and assemble again with --redo ({'; '.join(opt_errs)[:300]})"), flush=True)
    return entry


# ---------------------------------------------------------------- assembly


def phenomenon_checks(ws: Path, card: dict, rv: dict, dis: dict, opt: dict, phenomenon: dict, gold: dict, items: list[dict], fz: dict) -> dict:
    """Every machine check of the assembly, by name; an empty list is a check passed."""
    phen_id, fid = card["pair"]["phen_id"], card["phenomenon_name_id"]
    d = c.run_dir(ws, phen_id)
    law, cands = card["phenomenon"]["law"], {x["id"]: x for x in card["candidates"]}
    card_sha = sha256_file(c.card_file(ws, phen_id))
    g = {"phenomenon-established": [] if rv["established"] else [rv["cause"]]}

    g["inputs"] = list(rv["problems"])
    if dis["card_sha256"] != card_sha or opt["card_sha256"] != card_sha:
        g["inputs"].append("the distractors or the options were written on another version of the scene card")
    if opt["distractors_sha256"] != sha256_file(d / F_DISTRACTORS):
        g["inputs"].append("the options were written for other distractors; run options again")
    if {i["candidate_id"]: i["sha256"] for i in dis["images"]} != {k: i["sha256"] for k, i in rv["live"].items()}:
        g["inputs"].append("the accepted images are not those the distractors were chosen on; run distractors again")

    # The context changes after the images were drawn are context only (the card's own hash is checked above).
    log, revision, used = c.change_log(d), dis["card_revision"], sha256_text(phenomenon["context"])
    g["card-changes"] = []
    if revision == 0 and phenomenon["context"] != c.context_block(fz, card["context"]):
        g["card-changes"].append("the context is not the card's and the change record has no revision for it")
    entry = next((e for e in log if e["revision"] == revision), None) if revision else None
    if revision and (entry is None or entry["context_sha256"] != used or entry["images_touched"]):
        g["card-changes"].append(f"revision {revision} of the change record is missing, is not this context, or touched the images")

    again = c.phenomenon(card, dis["context"], opt["payload"]["distractors"], fz)
    g["byte-identical"] = [f"{q}: the text is not the same when rendered again" for q in QUESTIONS if again["text"][q] != phenomenon["text"][q]]
    g["byte-identical"] += [f"{q}: the context block is not in the text" for q in QUESTIONS if phenomenon["context"] not in phenomenon["text"][q]]
    if not all(phenomenon["text"][q].startswith(fz["instruction"] + "\n\n") for q in QUESTIONS):
        g["byte-identical"].append("the three questions do not open with the one instruction")
    for q in QUESTIONS:
        slot = SLOT_RE.search(phenomenon["text"][q])
        if slot:
            g["byte-identical"].append(f"{q}: unfilled slot {slot.group(0)}")
    if phenomenon["options"]["form"] != opt["form"]["statements"] or {k: v for k, v in phenomenon["options"]["law"].items() if k != "no-law"} != opt["law"]:
        g["byte-identical"].append("the options are not those written by step options; run options again")

    want = {"anomaly": {"consistent", "inconsistent"}, "law": {"tested", "no-law", *(x["id"] for x in dis["payload"]["distractors"])},
            "form": set(cands)}
    g["options"] = [f"{q}: the substantive options are {sorted(phenomenon['order'][q])}, not {sorted(want[q])}" for q in QUESTIONS
                    if set(phenomenon["order"][q]) != want[q] or len(phenomenon["order"][q]) != len(want[q])]
    if len(want["law"]) != 4:
        g["options"].append(f"law: {len(want['law']) - 1} law options; the question takes three")
    if not 2 <= len(cands) <= 4:
        g["options"].append(f"form: {len(cands)} candidates; the question takes two to four")
    g["options"] += [f"{q}: the order is not the phenomenon seed's" for q in QUESTIONS if phenomenon["order"][q] != order(fid, q, sorted(want[q]))]
    g["options"] += [f"{q}: the abstain option is not last" for q in QUESTIONS
                     if phenomenon["letters"][q][ABSTAIN[q]] != LETTERS[len(phenomenon["order"][q])]]

    question, _, _ = c.form_render(card, fz)
    g["slots"] = []
    if phenomenon["options"]["law"]["tested"] != law_option(fz, law["y"]["phrase"], law["x"]["phrase"]):
        g["slots"].append("law: the law under test's option is not the card's y and x phrases")
    if f"\n\n{question}\n\n" not in phenomenon["text"]["form"]:
        g["slots"].append("form: the question is not the stem filled with the card's phrases")
    for phrase in [law["y"]["phrase"]] + ([law["x"]["phrase"]] if card["modification"]["class"] == "relation" else []):
        g["slots"] += [f"{q}: the card's phrase {phrase!r} is not in the text verbatim" for q in ("law", "form") if phrase not in phenomenon["text"][q]]

    inverse = {q: {v: k for k, v in phenomenon["letters"][q].items()} for q in QUESTIONS}
    g["gold"] = []
    for cid, gl in gold.items():
        cand = cands[cid]
        right = {"anomaly": "consistent" if cand["is_real"] else "inconsistent", "law": "no-law" if cand["is_real"] else "tested", "form": cid}
        g["gold"] += [f"{cid} {q}: gold {gl[q]} is not the option {right[q]}" for q in QUESTIONS if inverse[q].get(gl[q]) != right[q]]
        g["gold"] += [f"{cid} {q}: the abstain option is gold" for q in QUESTIONS if gl[q] == phenomenon["letters"][q][ABSTAIN[q]]]

    per = {cid: sorted(i["question"] for i in items if i["candidate_id"] == cid) for cid in cands}
    g["items"] = [f"{cid}: items {per[cid]}" for cid in cands if per[cid] != (sorted(QUESTIONS) if cid in rv["live"] else [])]
    g["items"] += [f"{i['item_id']}: gold {i['gold']} is not the gold table's" for i in items
                   if i["gold"] != gold[i["candidate_id"]][i["question"]]]
    return g


def cmd_assemble(ws: Path, phen_id: str, redo: bool = False) -> dict:
    """The phenomenon's package, mechanically, with no model call."""
    d = c.run_dir(ws, phen_id)
    out = d / F_PHENOMENON
    if out.exists() and not redo:
        return read_json(out)
    card = c.load_card(ws, phen_id)
    rv = c.review(ws, phen_id, c.load_design(ws, phen_id))     # the review names every candidate drawn
    base = {"phenomenon_name_id": card["phenomenon_name_id"], "phen_id": phen_id,
            "review": {"file": f"image-construction/runs/{phen_id}/03-review.json", "sha256": rv["sha256"],
                       "submitted": (rv["record"] or {}).get("submitted", "")}}
    if not rv["established"]:
        rec = {**base, "state": "dead", "cause": rv["cause"], "assembled": stamp()}
        retire(d, F_PHENOMENON)
        write_json(out, rec)
        print(f"{phen_id}: phenomenon dead ({rv['cause']}); no questions", flush=True)
        return rec
    dis = need(d / F_DISTRACTORS, "the distractors and the reviewed context (step distractors)")
    opt = need(d / F_OPTIONS, "the options (step options)")
    for step, r in (("distractors", dis), ("options", opt)):
        if r["state"] != "done":
            raise SystemExit(f"{phen_id}: step {step} ended {r['state']}; not assembled")
    fz = c.frozen()
    phenomenon = c.phenomenon(card, dis["context"], opt["payload"]["distractors"], fz)
    gold = c.gold_table(card, phenomenon["letters"])
    items = [{"item_id": f"{card['phenomenon_name_id']}-{cid}-{q}", "candidate_id": cid, "question": q,
              "image": {"file": f"image-construction/runs/{phen_id}/{img['file']}", "sha256": img["sha256"], "served": img["served"]},
              "gold": gold[cid][q]} for cid, img in rv["live"].items() for q in QUESTIONS]
    checks = phenomenon_checks(ws, card, rv, dis, opt, phenomenon, gold, items, fz)
    failed = {k: v for k, v in checks.items() if v}
    rec = {**base, "state": "checks-failed" if failed else "assembled",
           "identity": {"card_version": card.get("card_version", ""), "card_revision": dis["card_revision"],
                        "card_sha256": sha256_file(c.card_file(ws, phen_id)), "distractors_sha256": sha256_file(d / F_DISTRACTORS),
                        "options_sha256": sha256_file(d / F_OPTIONS), "files": c.versions()},
           "seed": phenomenon["seed"], "order": phenomenon["order"], "letters": phenomenon["letters"],
           "text": {**phenomenon["text"], "context": phenomenon["context"], "sha256": {q: sha256_text(phenomenon["text"][q]) for q in QUESTIONS}},
           "delivery": DELIVERY,
           "gold": {cid: {**gl, "live": cid in rv["live"]} for cid, gl in gold.items()},
           "items": [] if failed else items,
           "receipt": {"checks": checks, "card_changes": [e for e in c.change_log(d) if e["revision"] <= dis["card_revision"]]},
           "assembled": stamp()}
    retire(d, F_PHENOMENON)
    write_json(out, rec)
    print(f"{phen_id}: phenomenon {rec['state']}" + (f": {json.dumps(failed, ensure_ascii=False)[:600]}" if failed else
                                                f", {len(items)} items from {len(rv['live'])} images"), flush=True)
    return rec


def accepted(ws: Path) -> list[str]:
    """Every phenomenon whose image review is read back and accepted, in phen_id order."""
    return sorted(f.parent.name for f in c.image_runs_dir(ws).glob("*/03-review.json") if read_json(f).get("scene") == "accepted")


def cmd_run(ws: Path, only: list[str], workers: int = 2, redo: bool = False) -> dict[str, str]:
    """The three steps for each phenomenon (only these, or every accepted one), workers at a time.
    A step whose output exists is not run again unless redo; a phenomenon stops at the first step not done.
    Returns, and prints, each phenomenon's outcome."""
    from concurrent.futures import ThreadPoolExecutor

    def one(phen: str) -> tuple[str, str]:
        try:
            for step in (cmd_distractors, cmd_options):
                rec = step(ws, phen, redo)
                if rec["state"] != "done":
                    return phen, f"{step.__name__[4:]} {rec['state']}: {'; '.join(rec.get('check_errors') or [])[:300]}"
            return phen, f"assembled: {cmd_assemble(ws, phen, redo)['state']}"
        except SystemExit as exc:
            return phen, f"stopped: {exc}"
    with ThreadPoolExecutor(max_workers=workers) as pool:
        out = dict(pool.map(one, only or accepted(ws)))
    counts: dict[str, int] = {}
    for phen, o in sorted(out.items()):
        print(f"{phen}: {o}", flush=True)
        counts[o.split(":")[0]] = counts.get(o.split(":")[0], 0) + 1
    print("; ".join(f"{k}: {v}" for k, v in sorted(counts.items())), flush=True)
    return out
