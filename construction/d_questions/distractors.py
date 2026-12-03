"""Distractors and context: one call that sees the accepted images of a phenomenon.

It writes the two distractor laws of the law question, and reviews the context sentence by sentence against
those images: 05-distractors-and-context.json. Every change to the context is appended to card-changes.jsonl.
The call's reply passes machine checks; a reply that fails is asked again with the errors attached, and three
failures in a row are recorded as mechanical-unresolved.
"""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from cosmos import ask as ask_mod
from cosmos import images, schema, usage
from cosmos.io import read_json, retire, sha256_file, sha256_text, stamp, write_json
from cosmos.prompts import load_prompt

from . import common as c
from .common import (CTX_SOURCES, DISTRACTORS_PROMPT, F_CHANGES, F_DISTRACTORS, JPEG_QUALITY, LETTERS, STEP_DISTRACTORS, contains,
                     name_forms, order)

PROTECTS = schema.arr(schema.obj({"image": schema.S, "explanation": schema.S}))
schema.register(STEP_DISTRACTORS, schema.obj({
    "law_buildable": schema.B,
    "distractors": schema.arr(schema.obj({"id": schema.S, "description": schema.S, "law_name": schema.S, "why_near": schema.S,
                                          "target_changes": schema.B, "reason": schema.S})),
    "considered": schema.arr(schema.obj({"description": schema.S, "reason": schema.S})),
    "context": schema.arr(schema.obj({"id": schema.S, "action": schema.enum("keep", "revise", "remove"), "text": schema.S,
                                      "reason": schema.S, "protects": PROTECTS})),
    "add": schema.arr(schema.obj({"text": schema.S, "source": schema.enum(*CTX_SOURCES), "sentences": schema.arr(schema.I),
                                  "refs": schema.arr(schema.S), "protects": PROTECTS, "reason": schema.S})),
}))


def reviewed(card: dict, payload: dict) -> list[dict]:
    """The context after the review: the kept and revised sentences in card order, then the added ones
    (a1, a2, ...)."""
    by = {e["id"]: e for e in payload.get("context") or []}
    out = []
    for k in card["context"]:
        e = by[k["id"]]
        if e["action"] != "remove":
            out.append({"id": k["id"], "text": e["text"].strip() if e["action"] == "revise" else k["text"], "protects": e["protects"]})
    return out + [{"id": f"a{i}", "text": a["text"].strip(), "protects": a["protects"]} for i, a in enumerate(payload.get("add") or [], 1)]


def context_changes(card: dict, payload: dict) -> list[dict]:
    """Every change the review made to the context, with the sentence before and after and its reason."""
    before = {k["id"]: k["text"] for k in card["context"]}
    out = [{"id": e["id"], "action": e["action"], "before": before[e["id"]], "after": e["text"].strip() if e["action"] == "revise" else "",
            "reason": e["reason"], "protects": e["protects"]} for e in payload["context"] if e["action"] != "keep"]
    return out + [{"id": f"a{i}", "action": "add", "before": "", "after": a["text"].strip(), "reason": a["reason"], "source": a["source"],
                   "sentences": a["sentences"], "refs": a["refs"], "protects": a["protects"]}
                  for i, a in enumerate(payload.get("add") or [], 1)]


def distractor_slots(card: dict, live: dict, fz: dict) -> dict:
    law, fid = card["phenomenon"]["law"], card["phenomenon_name_id"]
    cands = {x["id"]: x for x in card["candidates"]}
    worlds = []
    for cid in live:
        cand = cands[cid]
        if cand["is_real"]:
            continue
        rows = "\n".join(f"{ch['fact']} | {ch['to']} | {ch.get('appearance', '')}" for ch in cand.get("changes") or [])
        worlds.append(f"id: {cid}\nsubtype: {cand['subtype']}\nform: {cand['form']}\nchanges (fact | to | appearance):\n{rows}")
    excluded = [f"{m['id']} ({m['subtype']}, {m['form']}): {h['what']}" for m in card["phenomenon"]["menu"] if not m.get("is_real")
                for h in m.get("hits") or []]
    facts = [f"{f['id']} | {f['serves']} | {f['question']} | "
             + ((", ".join(f["answer"]) or "(no cell)") if f["kind"] == "locate" else str(f["answer"]))
             for f in c.shown_facts(card["original_image"]["reading"])]
    question, statements, errs = c.form_render(card, fz)
    if errs:
        raise SystemExit(f"{card['pair']['phen_id']}: the form statements cannot be rendered: {'; '.join(errs)}")
    form_order = order(fid, "form", list(statements))
    lines = [f"  {LETTERS[i]}. {statements[k]}" for i, k in enumerate(form_order)] + [f"  {LETTERS[len(form_order)]}. {fz['nota']}"]
    block = {"y": law["y"], "x": {k: law["x"][k] for k in ("statement", "phrase", "type")}, "f": {k: law["f"][k] for k in ("statement", "form")},
             "law_name": law["law_name"], "chain": law.get("chain") or []}
    return {"phenomenon": card["pair"]["phenomenon"], "law_block": json.dumps(block, ensure_ascii=False, indent=1),
            "target_observation": law["target_observation"], "excluded": "\n".join(excluded) or "(none)", "worlds": "\n\n".join(worlds),
            "facts": "\n".join(facts),
            "sentences": "\n".join(f"{s['n']} | {s['label']} | {s['text']}" for s in card["original_image"]["reading"].get("sentences") or [])
            or "(none)",
            "context": "\n".join(f"{k['id']} | {k['source']} | {', '.join(k.get('serves') or [])} | {k['text']}" for k in card["context"]),
            "stem_anomaly": fz["anomaly_stem"], "stem_law": fz["law_stem"], "law_fixed_options": f"  {fz['no_law']}\n  {fz['nota']}",
            "stem_form": question.replace("\n", "\n  "), "form_options": "\n".join(lines),
            "banned_context_words": "\n".join(fz["context_banned"] + name_forms(law["law_name"]))}


def sentence_checks(card: dict, cf_ids: list[str], fz: dict):
    """The two checks every context sentence passes, whoever wrote it: what it protects, and its wording."""
    shown = {"real", *cf_ids}
    banned = fz["context_banned"] + name_forms(card["phenomenon"]["law"]["law_name"])
    digits = set(re.findall(r"\d+", card["original_image"].get("description") or "")) | set(re.findall(r"\d+", card["pair"]["phenomenon"]))

    def protects(tag: str, items: list[dict]) -> list[str]:
        if not items:
            return [f"{tag}: protects is empty; a sentence for which no image and no second explanation can be named is a hint"]
        return [f"{tag}: protects names {p['image']!r}, which is neither real nor an accepted edited image {cf_ids}"
                for p in items if p["image"] not in shown] + [
            f"{tag}: protects {p['image']} has no explanation" for p in items if not p["explanation"].strip()]

    def wording(tag: str, text: str) -> list[str]:
        errs = []
        hits = c.has_word(text, banned)
        if hits:
            errs.append(f"{tag}: words no context sentence may contain: {hits}")
        bad = [n for n in re.findall(r"\d+", text) if n not in digits]
        if bad:
            errs.append(f"{tag}: numbers {bad} are not in the source description or the phenomenon's name")
        return errs

    return protects, wording


def distractor_check(card: dict, cf_ids: list[str], fz: dict):
    """The machine checks of the distractor step, and a list that records whether the call was repeated for
    law_buildable false. That repeat is not a check failure: the first answer that no two laws qualify is asked
    once more with the model's own reasons attached, and the second is taken."""
    law, menu = card["phenomenon"]["law"], card["phenomenon"]["menu"]
    ids = [k["id"] for k in card["context"]]
    forbidden = name_forms(law["law_name"]) + [n for ch in law.get("chain") or [] for n in name_forms(ch.get("law", ""))] + [
        h["what"] for m in menu if not m.get("is_real") for h in m.get("hits") or []]
    numbers = {s["n"] for s in card["original_image"]["reading"].get("sentences") or []}
    asked_again: list[bool] = []
    protects, wording = sentence_checks(card, cf_ids, fz)

    def check(p: dict) -> list[str]:
        errs = []
        ds = p["distractors"] if p["law_buildable"] else []
        if p["law_buildable"]:
            if [d["id"] for d in ds] != ["d1", "d2"]:
                errs.append("distractors must be exactly d1 and d2, in that order")
            for d in ds:
                if d["target_changes"] is not False:
                    errs.append(f"{d['id']}: target_changes must be false: a law that changes the target observation is no distractor")
                errs += [f"{d['id']}: {k} is empty" for k in ("description", "why_near", "reason") if not d[k].strip()]
                for k in ("law_name", "description"):
                    hits = [n for n in forbidden if contains(d[k], n)]
                    if hits:
                        errs.append(f"{d['id']}: its {k} names the law under test, a law on the chain or an excluded mechanism: {hits}")
            if len(ds) == 2 and c.normal(ds[0]["description"]) == c.normal(ds[1]["description"]):
                errs.append("the two distractors have the same description")
        elif not asked_again:
            asked_again.append(True)
            errs.append("law_buildable is false; asked once more, with the reasons you gave: "
                        + "; ".join(f"{x['description']}: {x['reason']}" for x in p["considered"]))
        entries = p["context"]
        if [e["id"] for e in entries] != ids:
            errs.append(f"context must have one entry per given sentence, in the order given: {ids}")
        for e in entries:
            tag = f"context {e['id']}"
            if e["action"] == "revise":
                if not e["text"].strip() or not e["reason"].strip():
                    errs.append(f"{tag}: a revise needs its new text and a reason")
                errs += wording(tag, e["text"])
            if e["action"] == "remove" and not e["reason"].strip():
                errs.append(f"{tag}: a remove needs a reason")
            if e["action"] != "remove":
                errs += protects(tag, e["protects"])
        for i, a in enumerate(p["add"], 1):
            tag = f"add a{i}"
            errs += [f"{tag}: {k} is empty" for k in ("text", "reason") if not a[k].strip()]
            if a["source"] == "photo-source" and (not a["sentences"] or any(n not in numbers for n in a["sentences"])):
                errs.append(f"{tag}: a photo-source sentence names the numbers of source sentences that exist: {sorted(numbers)}")
            errs += protects(tag, a["protects"]) + wording(tag, a["text"])
        if [e["id"] for e in entries] == ids:
            text = " ".join(k["text"] for k in reviewed(card, p))
            errs += [f"{d['id']}: its name {d['law_name']!r} appears in the context" for d in ds
                     if any(contains(text, n) for n in name_forms(d["law_name"]))]
        return errs

    return check, asked_again


def sent_copies(ws: Path, phen_id: str, live: dict, shown: list[str], into: Path) -> list[Path]:
    """The accepted images as sent, in the order given (the real image first, then the counterfactual ones)."""
    return [images.jpeg(c.image_runs_dir(ws) / phen_id / live[cid]["file"], into / f"{cid}.jpg", JPEG_QUALITY) for cid in shown]


def cmd_distractors(ws: Path, phen_id: str, redo: bool = False) -> dict:
    """The two distractor laws and the review of the context, in one call that sees the accepted images."""
    d = c.run_dir(ws, phen_id)
    out = d / F_DISTRACTORS
    if out.exists() and not redo:
        return read_json(out)
    card = c.load_card(ws, phen_id)
    rv = c.review(ws, phen_id, c.load_design(ws, phen_id))     # the review names every candidate drawn
    if rv["problems"]:
        raise SystemExit(f"{phen_id}: {'; '.join(rv['problems'])}")
    if not rv["established"]:
        raise SystemExit(f"{phen_id}: the phenomenon is not established ({rv['cause']}); no questions")
    fz = c.frozen()
    real = {x["id"] for x in card["candidates"] if x["is_real"]}
    cf_ids = [x for x in rv["live"] if x not in real]
    check, asked_again = distractor_check(card, cf_ids, fz)
    slots = distractor_slots(card, rv["live"], fz)
    shown = [x for x in rv["live"] if x in real] + cf_ids
    with tempfile.TemporaryDirectory(prefix="cosmos-images-", ignore_cleanup_errors=True) as tmp:
        payload, errors = ask_mod.ask(d, STEP_DISTRACTORS, DISTRACTORS_PROMPT, slots, sent_copies(ws, phen_id, rv["live"], shown, Path(tmp)), check)
    if ask_mod.transport_failed(errors):
        raise SystemExit(f"{phen_id}: {errors[0][:300]}; nothing written")
    state = "mechanical-unresolved" if errors else "done" if payload["law_buildable"] else "law-unbuildable"
    ctx = reviewed(card, payload) if not errors else []
    changes = context_changes(card, payload) if not errors else []
    revision = len(c.change_log(d)) + 1 if changes else 0
    prompt = load_prompt(DISTRACTORS_PROMPT)
    rec = {"phen_id": phen_id, "phenomenon_name_id": card["phenomenon_name_id"], "card_sha256": sha256_file(c.card_file(ws, phen_id)),
           "review_sha256": rv["sha256"], "images": [{"candidate_id": k, **img} for k, img in rv["live"].items()],
           "sent_as": f"JPEG, quality {JPEG_QUALITY}, at the accepted image's size", "prompt_version": prompt.version,
           "prompt_file_sha256": sha256_file(DISTRACTORS_PROMPT), "model": ask_mod.STEP_MODEL.get(STEP_DISTRACTORS, usage.DEFAULT_MODEL),
           "effort": ask_mod.STEP_EFFORT.get(STEP_DISTRACTORS, ask_mod.DEFAULT_EFFORT),
           "law_buildable_asked_again": bool(asked_again), "state": state, "check_errors": errors, "payload": payload,
           "context": ctx, "card_revision": revision, "written": stamp()}
    retire(d, F_DISTRACTORS)
    write_json(out, rec)
    if changes:
        entry = {"revision": revision, "step": "04-05 distractors and context", "prompt_version": prompt.version, "at": rec["written"],
                 "card_sha256": rec["card_sha256"], "context_sha256": sha256_text(c.context_block(fz, ctx)), "images_touched": False,
                 "changes": changes}
        with (d / F_CHANGES).open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"{phen_id}: distractors and context {state}" + (f": {'; '.join(errors)[:400]}" if errors else
                                                             f"; {len(changes)} context change(s), card revision {revision}"), flush=True)
    return rec
