"""Design of one original image: which candidate worlds can be drawn on it, the values of x it
carries and how x is established, the context sentences, and the regions the editor may change.

The design runs on every image that passes the screen, before the image is selected; code then checks it
without a further model call (the values of x, the real check, the candidates the real image rules out).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from cosmos import config
from cosmos.io import need, write_json
from cosmos.schema import I, S, arr, enum, obj, register
from cosmos.ask import ask
from cosmos.forms import PEAK_FORMS, THRESHOLD_FORMS
from cosmos.paths import D_PRE, D_READ, F_EXP, F_DESIGN
from cosmos.vocab import banned_context_words, stems

from .change_lists import before_change_lists, values_short
from .common import PROMPTS, Call, CTX_SOURCES, JUDGED, ORIGINAL_IMAGE_DEATHS, SERVES, SIDES, THRESHOLD_SIDES, has_word, load_card, norm, step_dir
from .image_reading import fact_index, fact_lines, load_facts, usable_fact
from .screening import original_image_path, screening_record
from .text_derivation import card_for_design

register("design", obj({
        "verdict": enum("designable", "not-designable"), "death": enum(*ORIGINAL_IMAGE_DEATHS), "reason": S,
        "modification": obj({"class": enum("relation", "variable")}),
        "candidates": arr(obj({
            "id": S, "menu_id": S, "role": enum("gold", "distractor"), "reason": S, "constant": S, "pivot": S,
            "refs": arr(S), "x_star_values": arr(obj({"value": S, "refs": arr(S)})), "blocked_by": arr(S),
        })),
        "x": obj({
            "route": S, "values": arr(obj({"value": S, "refs": arr(S)})),
            "threshold_basis": obj({"sides": arr(obj({"value": S, "side": enum("below", "above")})), "refs": arr(S), "sentences": arr(I)}),
            "scene_fact": obj({"context": S, "sentences": arr(I), "refs": arr(S)}),
            "high_side": enum("", *SIDES),
            "peak_side": obj({"side": enum(*THRESHOLD_SIDES), "context": S}),
        }),
        "context": arr(obj({"id": S, "text": S, "source": enum(*CTX_SOURCES), "sentences": arr(I), "refs": arr(S),
                              "serves": arr(S)})),
        "editing": obj({
            "edit_regions": arr(obj({"of": S, "cells": arr(S)})),
            "scene_invariants": arr(S), "x_cues": arr(S), "paired": arr(S),
        }),
    }))



def original_image_block(d: Path, pid: str) -> dict:
    rec = screening_record(d, pid)
    exp = need(d / F_EXP, "expectations")
    return {**rec["candidate"], "expectations": exp["payload"], "screening": rec["payload"],
            "reading": {"facts_file": f"{D_READ}/{pid}/facts.json"}}


def all_refs(p: dict) -> list[str]:
    refs = []
    for c in p.get("candidates") or []:
        refs += c.get("refs") or []
        for v in c.get("x_star_values") or []:
            refs += v.get("refs") or []
    x = p.get("x") or {}
    for v in x.get("values") or []:
        refs += v.get("refs") or []
    refs += (x.get("threshold_basis") or {}).get("refs") or []
    refs += (x.get("scene_fact") or {}).get("refs") or []
    for c in p.get("context") or []:
        refs += c.get("refs") or []
    ed = p.get("editing") or {}
    for k in ("scene_invariants", "x_cues", "paired"):
        refs += ed.get(k) or []
    return refs


def check_design(p: dict, cardv: dict, fx: dict, banned: list[str], phen: str, description: str) -> list[str]:
    errs = []
    if p.get("verdict") not in ("designable", "not-designable"):
        return ["verdict must be designable or not-designable"]
    if p.get("death") not in ORIGINAL_IMAGE_DEATHS:
        errs.append(f"death must be one of {ORIGINAL_IMAGE_DEATHS}")
    if p.get("verdict") == "not-designable":
        return errs + ([] if p.get("death") else ["a not-designable sketch needs a death"])
    if p.get("death"):
        errs.append("death must be empty when the verdict is designable")
    menu = {m["id"]: m for m in cardv["menu"]}
    fi = fact_index(fx)
    sents = {s["n"]: s for s in fx["sentences"]}
    cands = p.get("candidates") or []
    mids = [c.get("menu_id") for c in cands]
    if not 2 <= len(cands) <= 4:
        errs.append("candidates has two to four entries: the real one, at least one to draw, and the clean others")
    if len(set(mids)) != len(mids) or any(m not in menu for m in mids):
        errs.append("every candidate names a distinct menu entry of the card")
    reals = [c for c in cands if menu.get(c.get("menu_id"), {}).get("is_real")]
    if len(reals) != 1:
        errs.append("exactly one candidate is the card's real entry")
    elif reals[0].get("role") != "gold":
        errs.append("the real entry's role is gold")
    ctx_ids = [c.get("id", "") for c in p.get("context") or []]
    if ctx_ids != [f"k{i}" for i in range(1, len(ctx_ids) + 1)]:
        errs.append("context ids must run k1, k2, ... in order")
    cls = (p.get("modification") or {}).get("class")
    if cls not in ("relation", "variable"):
        errs.append("modification.class must be relation or variable")
    xt = cardv["law"]["x"]["type"]
    golds = 0
    for i, c in enumerate(cands):
        m = menu.get(c.get("menu_id"))
        if not m:
            continue
        tag = f"candidates[{i}] ({c.get('menu_id')})"
        if c.get("id") != f"c{i + 1}":
            errs.append(f"{tag}.id must be c{i + 1}")
        if c.get("role") not in ("gold", "distractor"):
            errs.append(f"{tag}.role must be gold or distractor")
        if c.get("role") == "gold" and not m.get("is_real"):
            golds += 1
            if not m.get("eligible"):
                errs.append(f"{tag}: the card marks this entry as not eligible to be drawn ({m.get('eligibility_note')})")
            bb = c.get("blocked_by") or []
            if m.get("needs_exclusion") and (len(bb) != m["needs_exclusion"] or any(k not in ctx_ids for k in bb)):
                errs.append(f"{tag}: {m['needs_exclusion']} real case(s) with a nameable cause make the same picture; blocked_by "
                            "lists, for each case in the order of its hits, the id of the context sentence that rules its cause out "
                            "(one sentence may serve several cases)")
        st = m.get("subtype")
        if st == "flatten" and (not c.get("constant") or not c.get("refs")):
            errs.append(f"{tag}: a flatten candidate needs a constant and the fact ids it is taken from")
        if st == "switch-off" and not c.get("constant"):
            errs.append(f"{tag}: a switch-off candidate needs its null value as constant")
        if st == "peak" and (not c.get("pivot") or not c.get("refs") or xt != "continuous"):
            errs.append(f"{tag}: a peak candidate needs a pivot with fact ids, and a continuous x")
        if st == "swap-variable" and (not c.get("x_star_values") or cls != "variable"):
            errs.append(f"{tag}: a swap-variable candidate needs x_star_values and the variable class")
        if cls == "variable" and not m.get("is_real") and st != "swap-variable":
            errs.append(f"{tag}: in the variable class every counterfactual candidate swaps the variable")
    if golds < 1:
        errs.append("at least one counterfactual candidate must be gold")
    for r in all_refs(p):
        if not usable_fact(fi.get(r)):
            errs.append(f"reference {r!r} " + (UNCLEAR_REF if fi.get(r) else "is not a fact of this photograph listed in the facts"))
    x = p.get("x") or {}
    if x.get("route") not in {r["id"] for r in cardv["routes"]}:
        errs.append("x.route must be the id of one of the card's routes")
    if cardv.get("sided_questions") and x.get("high_side") not in SIDES:
        errs.append(f"the card asks {cardv['sided_questions']} in picture sides: x.high_side must name the side where x is high")
    if not cardv.get("sided_questions") and x.get("high_side"):
        errs.append("x.high_side is only for a card that asks questions in picture sides")
    # A real peak or valley shown by two values: both lie on one side of the turn, and a context sentence states which.
    ps = x.get("peak_side") or {}
    peak = cardv["law"]["f"]["form"] in PEAK_FORMS and xt != "binary"
    if peak and len({norm(v.get("value")) for v in x.get("values") or []}) == 2 and (
            ps.get("side") not in ("below", "above") or ps.get("context") not in ctx_ids):
        errs.append("the real form is a peak or valley and the picture carries two values of x: both lie on one side of the "
                    "turn; give that side in x.peak_side.side (below or above) and in x.peak_side.context the id of the "
                    "context sentence that states it")
    if not peak and (ps.get("side") or ps.get("context")):
        errs.append("x.peak_side is only for a real form that is a peak or valley")
    if xt == "binary":
        # one value is enough when the candidates can be told apart on it: the pre-check requires every
        # picture of the phenomenon to be explained by exactly one candidate
        want = [norm(v) for v in cardv["law"]["x"].get("values") or []]
        got = [norm(v.get("value")) for v in x.get("values") or []]
        if any(v not in want for v in got) or len(set(got)) != len(got) or got != sorted(got, key=want.index):
            errs.append(f"a binary x lists the card's values this picture shows, in the card's order: {cardv['law']['x'].get('values')}")
    if not x.get("values"):
        errs.append("x.values is empty")
    tb = x.get("threshold_basis") or {}
    # only the real form's threshold is asked for: a counterfactual that needs one the picture cannot show is dropped
    if {menu[m]["form"] for m in mids if m in menu and menu[m].get("is_real")} & set(THRESHOLD_FORMS) and not (
            tb.get("sides") and (tb.get("refs") or tb.get("sentences"))):
        errs.append(f"{NO_BASIS} give in x.threshold_basis the side of each value and its basis "
                    "(fact ids or caption sentences), or give the verdict not-designable with death x-insufficient")
    for k in ("threshold_basis", "scene_fact"):
        for n in (x.get(k) or {}).get("sentences") or []:
            s = sents.get(n)
            if not s:
                errs.append(f"x.{k}: sentence {n} does not exist")
            elif s["label"] != "reports-condition":
                errs.append(f"x.{k}: sentence {n} is labelled {s['label']}; only reports-condition sentences can establish x")
    sf = (x.get("scene_fact") or {}).get("context", "")
    if sf and sf not in ctx_ids:
        errs.append("x.scene_fact.context must be the id of one context sentence")
    names = [n for n in [cardv["law"].get("law_name", "")] if n]
    digits_ok = set(re.findall(r"\d+", description)) | set(re.findall(r"\d+", phen))
    for i, c in enumerate(p.get("context") or []):
        tag = f"context[{i}]"
        if not c.get("text") or not c.get("serves"):
            errs.append(f"{tag}: text and serves are required")
        if any(s not in SERVES for s in c.get("serves") or []):
            errs.append(f"{tag}.serves not in the closed set")
        if c.get("source") not in CTX_SOURCES:
            errs.append(f"{tag}.source not in the closed set")
        if c.get("source") == "photo-source":
            if not c.get("sentences") or any(n not in sents for n in c["sentences"]):
                errs.append(f"{tag}: a photo-source sentence names existing caption sentence numbers")
        bad = [n for n in re.findall(r"\d+", c.get("text", "")) if n not in digits_ok]
        if bad:
            errs.append(f"{tag}: numbers {bad} are not in the caption or the phenomenon name")
        hits = has_word(c.get("text", ""), banned + names)
        if hits:
            errs.append(f"{tag} contains banned words or a law name: {hits}")
    ed = p.get("editing") or {}
    if not ed.get("edit_regions"):
        errs.append("editing.edit_regions is empty")
    moving = [r for r in ed.get("x_cues") or [] if (fi.get(r) or {}).get("serves") in JUDGED or r in (ed.get("paired") or [])]
    if moving:
        errs.append(f"editing.x_cues {moving} serve target or are paired: they change with y and cannot be kept as x cues")
    for i, r in enumerate(ed.get("edit_regions") or []):
        f = fi.get(r.get("of"))
        if not f or f["kind"] != "locate":
            errs.append(f"edit_regions[{i}].of must name a locate question")
        elif not r.get("cells") or any(c.upper() not in f["answer"] for c in r["cells"]):
            errs.append(f"edit_regions[{i}].cells must be among the cells voted for {r.get('of')}: {f['answer']}")
    return errs


UNCLEAR_REF = "is a fact the readers left unclear, or one in a cell whose x is uncertain: it cannot be used"
NO_BASIS = "the real form has a threshold:"


def evidence_death(errors: list[str]) -> str:
    """The death of a design whose only faults, after the re-ask, are missing evidence: a threshold
    with no basis (x-insufficient) or a fact the readers left unclear (fact-unknown). Such a design
    cannot establish what it claims, which is a death, not a mechanical failure. Empty otherwise."""
    kinds = ["x-insufficient" if NO_BASIS in e else "fact-unknown" if UNCLEAR_REF in e else "" for e in errors]
    if not kinds or "" in kinds:
        return ""
    return "x-insufficient" if "x-insufficient" in kinds else "fact-unknown"


def enough_values(p: dict, cardv: dict) -> tuple[bool, str]:
    """Whether the values of x on this original image can show the law at all (computed): one value for a
    binary x, an ordered pair otherwise, and values on both sides of the threshold when the real form
    has one. A real peak or valley needs only the pair, both on one side of its turn (check_design:
    x.peak_side). A counterfactual candidate whose form needs more values is dropped before reasoning
    (short_of_values); the original image is not failed for it."""
    menu = {m["id"]: m for m in cardv["menu"]}
    x, x_type = p["x"], cardv["law"]["x"]["type"]
    n = len({norm(v.get("value")) for v in x.get("values") or []})
    if x_type == "binary":
        return (n >= 1, "the picture carries no value of x")
    real = next((menu[c["menu_id"]] for c in p["candidates"] if menu.get(c.get("menu_id"), {}).get("is_real")), None)
    why = values_short(real["form"], x, x_type) if real and real["form"] not in PEAK_FORMS else ""
    if why:
        return False, why
    if n < 2:
        return False, f"the picture carries {n} value of x; an ordered pair is needed at least"
    return True, ""


DESIGN_PROMPT = PROMPTS / "design.md"


def design_slots(cardv: dict, fx: dict, original_image: dict, banned: list[str]) -> dict:
    sentence_lines = "\n".join(f"{s['n']} | {s['label']} | {s['text']}" for s in fx["sentences"]) or "(the source has no description)"
    return {"card": json.dumps(cardv, ensure_ascii=False, indent=1), "facts": fact_lines(fx), "sentences": sentence_lines,
            "source_title": original_image.get("title", ""), "grid": fx["grid"]["text"], **stems(),
            "banned_context_words": "\n".join(banned)}


def design_calls(ws: Path, d: Path, row: dict, args) -> list[Call]:
    """The model call of the design of one image (args.original image), filled and not sent."""
    pid = args.original_image
    slots = design_slots(card_for_design(load_card(d)), load_facts(d, pid), original_image_block(d, pid), banned_context_words())
    return [Call(f"design {pid}", DESIGN_PROMPT, "User Template", slots)]


def cmd_design(args) -> None:
    """The design of one original image, before it is selected, and then every check that needs no
    further model call: whether its values of x can show the law (enough_values), the real check and
    the candidates the real image rules out (before_change_lists). An image passes the design
    pre-check when its design record is designable."""
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    crec = load_card(d)
    cardv = card_for_design(crec)
    pid = args.original_image
    fx = load_facts(d, pid)
    w = d / D_PRE / pid
    original_image = original_image_block(d, pid)
    write_json(w / "original-image.json", original_image)
    grid = d / D_READ / pid / "grid.jpg"
    banned = banned_context_words()
    slots = design_slots(cardv, fx, original_image, banned)
    payload, errors = ask(d, "design", DESIGN_PROMPT, slots, [original_image_path(d, pid), grid],
                          lambda p: check_design(p, cardv, fx, banned, row["phenomenon"], original_image.get("description") or ""), original_image=pid)
    verdict, death, reason = payload.get("verdict", ""), payload.get("death", ""), payload.get("reason", "")
    checks = {}
    mechanical = bool(errors)
    if errors and (why := evidence_death(errors)):
        verdict, death, reason, mechanical = "not-designable", why, "after the re-ask: " + "; ".join(errors), False
    elif not errors and verdict == "designable":
        ok, why = enough_values(payload, cardv)
        if not ok:
            verdict, death, reason = "not-designable", "x-insufficient", why
        else:
            chk = before_change_lists(crec, payload, fx)
            checks = {"real_check": chk["real_check"], "set_aside": chk["set_aside"], "demoted": chk["status"],
                      "to_reason": [c["id"] for c in chk["cf"]]}
            if chk["death"]:
                verdict, death, reason = "not-designable", chk["death"], chk["why"]
    write_json(w / F_DESIGN, {"payload": payload, "check_errors": errors, "verdict": "mechanical-unresolved" if mechanical else verdict,
                              "death": death, "reason": reason, "checks": checks})
    print(f"design {pid} -> {w / F_DESIGN}  verdict={verdict} death={death!r}  check_errors={len(errors)}")
