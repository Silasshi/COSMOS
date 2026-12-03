"""The explanation both human steps show a person about one phenomenon: the law, and the versions the scene can
be redrawn in. Written once per phenomenon, cached in <run folder>/05-explanation.json.

  the law      one sentence: how y goes with x in the real world
  each form    two sentences per counterfactual form: how the law differs, and what the picture would show

The law sentence and each form's first sentence are frozen templates (`cosmos.forms`), one per form of the law,
filled with the card's own words for x and y (and, as the form needs, x's two values, the switched-off level, or
the variable that takes x's place): a form always reads the same. The picture sentence is written by a model
from the phenomenon card's predicted answers for that form and nothing else. Selecting the original image lists
every counterfactual form the card can draw, both sentences each (`forms.block`); the image review states only
the law (`forms.law_block`) and opens each version with that form's first sentence.
"""

from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

from cosmos import ask as ask_mod
from cosmos import forms, schema
from cosmos.io import read_json, set_aside, write_json
from cosmos.paths import F_CARD, F_SCENE, PROMPTS_ROOT
from cosmos.prompts import load_prompt

PROMPT_FILE = PROMPTS_ROOT / "construction" / "human_review" / "selection-explanation.md"
FILE = "05-explanation.json"
STEP = "explain"
ask_mod.STEP_EFFORT.setdefault(STEP, "medium")
schema.register(STEP, schema.obj({"versions": schema.arr(schema.obj({"id": schema.S, "picture": schema.S}))}))
# A grid cell, row or column named in a sentence a person reads.
CELL = re.compile(r"\b[A-Z][1-9][0-9]?\b|\b(?:[Rr]ows?|[Cc]olumns?)\s+[0-9A-H]\b")


def ids_needed(d: Path) -> list[str]:
    """The counterfactual forms the explanation must cover, in menu order: every form the card can draw, and
    every form the design record drew a gold variant in (when there is one)."""
    card = read_json(d / F_CARD)
    eligible = {k for k, v in ((card.get("derived") or {}).get("menu") or {}).items() if v.get("eligible")}
    drawn = set()
    if (d / F_SCENE).exists():
        drawn = {x["menu_id"] for x in read_json(d / F_SCENE)["candidates"]
                 if x.get("role") == "gold" and not x.get("is_real") and x.get("status", "candidate") == "candidate"}
    return [m["id"] for m in card["payload"]["menu"] if not m["is_real"] and (m["id"] in eligible or m["id"] in drawn)]


def versions_slot(card: dict, menu: list[dict]) -> str:
    """The questions of the card and the answers each form would give, as the prompt lists them."""
    qs = {q["id"]: q["question"] for q in card["questionnaire"]}
    out = []
    for m in menu:
        rows = [f"  {qs.get(p['q'], p['q'])} -> {' / '.join(p['allowed'])}" for p in m["predicted"]]
        out.append(f"{m['id']}:\n" + "\n".join(rows))
    return "\n\n".join(out)


def explanation(d: Path) -> dict:
    """The phenomenon's explanation record, written (one model call) when missing, when the phenomenon card
    changed, or when a form it must cover is missing; an earlier record moves into attempts/<n>/ first."""
    f = d / FILE
    card_sha = hashlib.sha256((d / F_CARD).read_bytes()).hexdigest()
    need = ids_needed(d)
    if f.exists():
        old = read_json(f)
        if old["card_sha256"] == card_sha and set(need) <= {x["id"] for x in old["forms"]} and not old.get("check_errors"):
            return old
    card = read_json(d / F_CARD)["payload"]
    law, kind = card["law"], forms.x_kind(card["law"])
    menu = [m for m in card["menu"] if m["id"] in need]
    real = next(m for m in card["menu"] if m["is_real"])
    for m in [real] + menu:                      # every form must have its template before anything is asked
        forms.template(m["subtype"], m["form"], kind)

    def check(p: dict) -> list[str]:
        got = [v.get("id") for v in p.get("versions") or []]
        errs = [] if sorted(got) == sorted(need) and len(got) == len(set(got)) else [f"versions must be exactly {need}, each once; got {got}"]
        for v in p.get("versions") or []:
            t = (v.get("picture") or "").strip()
            if not t:
                errs.append(f"{v.get('id')}: empty picture sentence")
            elif CELL.search(t):
                errs.append(f"{v.get('id')}: names a grid cell, row or column: {t}")
        return errs

    payload, errors = ask_mod.ask(d, STEP, PROMPT_FILE, {"subject": law.get("target_observation", ""),
                                                         "versions": versions_slot(card, menu)}, [], check) if menu else ({"versions": []}, [])
    pictures = {v["id"]: v["picture"].strip() for v in payload.get("versions", [])}
    rec = {"card_sha256": card_sha, "prompt_file_sha256": hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest(),
           "prompt_version": load_prompt(PROMPT_FILE).version, "written": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "check_errors": errors, "x_kind": kind, "x": law["x"]["phrase"], "y": law["y"]["phrase"],
           "values": list(law["x"].get("values") or [])[:2] if kind == "binary" else [],
           "real": {"id": real["id"], "subtype": real["subtype"], "form": real["form"]},
           "forms": [{"id": m["id"], "subtype": m["subtype"], "form": m["form"], "z": m.get("x_star", "") if m["subtype"] == "swap-variable" else "",
                      "off": m.get("null", "") if m["subtype"] == "switch-off" else "", "picture": pictures.get(m["id"], "")} for m in menu],
           "payload": payload}
    if f.exists():
        set_aside(d, [FILE])
    write_json(f, rec)
    if errors:
        raise SystemExit(f"{d.name}: the explanation failed its check: {'; '.join(errors)[:300]}")
    return rec
