"""Option wording: the form statements, rendered from the frozen templates without a model, and one text-only
call for the phrases of the two distractor laws: 06-option-writing.json."""

from __future__ import annotations

import re
from pathlib import Path

from cosmos import ask as ask_mod
from cosmos import schema, usage
from cosmos.io import need, read_json, retire, sha256_file, stamp, write_json
from cosmos.prompts import load_prompt

from . import common as c
from .common import F_DISTRACTORS, F_OPTIONS, OPTIONS_PROMPT, STEP_OPTIONS, WAIVABLE, law_option

schema.register(STEP_OPTIONS, schema.obj({"distractors": schema.arr(schema.obj({"id": schema.S, "y_phrase": schema.S, "x_phrase": schema.S}))}))


def form_check(card: dict, statements: dict[str, str], errs: list[str]) -> list[str]:
    """The form statements: rendered for every candidate (two to four), pairwise different, and within
    LENGTH_RATIO of one another in words."""
    errs = list(errs)
    if not 2 <= len(card["candidates"]) <= 4:
        errs.append(f"the card has {len(card['candidates'])} candidates; the form question takes two to four")
    texts = list(statements.values())
    if len(set(texts)) != len(texts):
        errs.append(f"two candidates render the same statement: {statements}")
    words = {cid: c.word_count(t) for cid, t in statements.items()}
    if words and max(words.values()) > c.LENGTH_RATIO * min(words.values()):
        errs.append(f"the statements' word counts {words} differ by more than a factor of {c.LENGTH_RATIO}")
    return errs


def options_check(card: dict, ids: list[str], fz: dict, scene: set[str]):
    law = card["phenomenon"]["law"]
    y, x = law["y"]["phrase"], law["x"]["phrase"]

    def check(p: dict) -> list[str]:
        ds = p["distractors"]
        if [d["id"] for d in ds] != ids:
            return [f"distractors must be exactly {ids}, in that order"]
        errs = []
        for d in ds:
            phrases = f"{d['y_phrase']} {d['x_phrase']}"
            errs += [f"{d['id']}: {k} is empty" for k in ("y_phrase", "x_phrase") if not d[k].strip()]
            if c.same(d["y_phrase"], y):
                errs.append(f"{d['id']}: y_phrase is the quantity of the law under test")
            hits = c.has_word(phrases, fz["marker"])
            if hits:
                errs.append(f"{d['id']}: marker words {hits}")
        if len(ds) == 2 and c.same(ds[0]["y_phrase"], ds[1]["y_phrase"]) and c.same(ds[0]["x_phrase"], ds[1]["x_phrase"]):
            errs.append("the two distractors have the same phrases")
        if errs:
            return errs
        opts = {"tested": law_option(fz, y, x), **{d["id"]: law_option(fz, d["y_phrase"].strip(), d["x_phrase"].strip()) for d in ds}}
        words = {k: c.word_count(v) for k, v in opts.items()}
        if max(words.values()) > c.LENGTH_RATIO * min(words.values()):
            errs.append(f"the three law options' word counts {words} differ by more than a factor of {c.LENGTH_RATIO}: "
                        f"write the distractor phrases to the length of the law under test's")
        shared = {k: sorted({w for w in re.findall(r"[a-z][a-z'-]+", v.lower()) if w not in fz["stop"] and c.stem(w) in scene})
                  for k, v in opts.items()}
        if len(shared["tested"]) > max(len(shared[i]) for i in ids):
            errs.append(f"scene words: the option of the law under test shares {shared['tested']} with the scene, the distractors "
                        + ", ".join(f"{i} {shared[i]}" for i in ids) + "; the law under test's option may not share more than the "
                        "higher of the two (use those words in a distractor phrase where they are true of it)")
        return errs

    return check


def cmd_options(ws: Path, phen_id: str, redo: bool = False) -> dict:
    """The form statements from the templates, and the distractor phrases in one call without images."""
    d = c.run_dir(ws, phen_id)
    out = d / F_OPTIONS
    if out.exists() and not redo:
        return read_json(out)
    dis = need(d / F_DISTRACTORS, "the distractors and the reviewed context (step distractors)")
    if dis["state"] != "done":
        raise SystemExit(f"{phen_id}: step distractors ended {dis['state']}; no options")
    if dis["card_sha256"] != sha256_file(c.card_file(ws, phen_id)):
        raise SystemExit(f"{phen_id}: the scene card changed since the distractors were chosen; run distractors again")
    card = c.load_card(ws, phen_id)
    fz = c.frozen()
    law = card["phenomenon"]["law"]
    question, statements, render_errs = c.form_render(card, fz)
    decided = c.author(ws, phen_id)
    form_errors = [e for e in form_check(card, statements, render_errs)
                 if not any(e.startswith(WAIVABLE[w]) for w in decided["waived"])]
    ds = dis["payload"]["distractors"]
    slots = {"y_phrase": law["y"]["phrase"], "x_phrase": law["x"]["phrase"],
             "distractor_laws": "\n".join(f"{x['id']} | {x['description']} | {x['law_name']}" for x in ds),
             "stem_law": fz["law_stem"], "marker_words": "\n".join(fz["marker"])}
    check = options_check(card, [x["id"] for x in ds], fz, c.scene_words(card, dis["context"], fz["stop"]))
    payload, errors = ask_mod.ask(d, STEP_OPTIONS, OPTIONS_PROMPT, slots, [], check)
    if ask_mod.transport_failed(errors):
        raise SystemExit(f"{phen_id}: {errors[0][:300]}; nothing written")
    state = "mechanical-unresolved" if errors else "form-unbuildable" if form_errors else "done"
    law_part = {} if errors else {"tested": law_option(fz, law["y"]["phrase"], law["x"]["phrase"]),
                            **{p["id"]: law_option(fz, p["y_phrase"].strip(), p["x_phrase"].strip()) for p in payload["distractors"]}}
    rec = {"phen_id": phen_id, "phenomenon_name_id": card["phenomenon_name_id"], "card_sha256": dis["card_sha256"],
           "distractors_sha256": sha256_file(d / F_DISTRACTORS), "prompt_version": load_prompt(OPTIONS_PROMPT).version,
           "prompt_file_sha256": sha256_file(OPTIONS_PROMPT), "model": ask_mod.STEP_MODEL.get(STEP_OPTIONS, usage.DEFAULT_MODEL),
           "effort": ask_mod.STEP_EFFORT.get(STEP_OPTIONS, ask_mod.DEFAULT_EFFORT),
           "form": {"question": question, "statements": statements, "errors": form_errors}, "law": law_part, "author": decided,
           "state": state, "check_errors": errors, "payload": payload, "written": stamp()}
    retire(d, F_OPTIONS)
    write_json(out, rec)
    print(f"{phen_id}: options {state}" + (f": {'; '.join(errors or form_errors)[:400]}" if errors or form_errors else ""), flush=True)
    return rec
