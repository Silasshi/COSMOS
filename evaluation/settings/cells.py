"""The cells of every setting: which question a cell asks, whether the image is sent, described in its place or
left out, and which blocks are set between the context and the question.

A setting is a group of cells run and scored together. A cell is asked of every image of every phenomenon (scope
"all"), of the counterfactual images only ("counterfactual"), or once per phenomenon ("phenomenon"). The text of a
cell is built from the phenomenon's package (its three question texts), its scene card and the frozen strings of
the evaluation prompts; no model writes any of it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from cosmos import mdblocks
from cosmos.canonical import canonical
from cosmos.io import read_json
from cosmos.paths import F_SCENE, Workspace
from cosmos.release import real_candidate
from cosmos.scoring import QUESTIONS

from .. import units as U

OPPOSITE = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}
UNCLEAR = "unclear"
NOT_CLEAR = U.frozen_strings(U.ANSWER_KEY_FILE)["NOT-CLEAR"]      # the words the description gives an answer the original image does not read clearly


@dataclass(frozen=True)
class Cell:
    setting: str
    name: str
    question: str            # anomaly, law or form (read as an option letter); knowledge, observation or deduction (a probe)
    shown: str               # image, described or none
    blocks: tuple = ()       # set between the context block and the question, in this order
    scope: str = "all"       # all, counterfactual or phenomenon
    context: bool = True     # False: the context block is left out
    description: str = ""


def _c(setting: str, name: str, question: str, shown: str = "image", blocks: tuple = (), scope: str = "all",
       context: bool = True, description: str = "") -> Cell:
    return Cell(setting, name, question, shown, blocks, scope, context, description)


_CELLS = (
    _c("main", "anomaly", "anomaly", description="image and context, Anomaly"),
    _c("main", "law", "law", description="image and context, Law"),
    _c("main", "form", "form", description="image and context, Form"),
    _c("no-image", "anomaly", "anomaly", "none", scope="phenomenon", description="the context alone, Anomaly"),
    _c("no-image", "law", "law", "none", scope="phenomenon", description="the context alone, Law"),
    _c("no-image", "form", "form", "none", scope="phenomenon", description="the context alone, Form"),
    _c("no-context", "anomaly", "anomaly", context=False, description="the image alone, Anomaly"),
    _c("no-context", "law", "law", context=False, description="the image alone, Law"),
    _c("no-context", "form", "form", context=False, description="the image alone, Form"),
    _c("oracle", "anomaly", "anomaly", "described", description="Anomaly on the oracle description of the image"),
    _c("oracle", "law", "law", "described", description="Law on the oracle description of the image"),
    _c("oracle", "form", "form", "described", description="Form on the oracle description of the image"),
    _c("oracle", "anomaly+laws", "anomaly", "described", ("candidates",), description="Anomaly on the description, with the three candidate laws"),
    _c("oracle", "anomaly+expectation", "anomaly", "described", ("expectation",), description="Anomaly on the description, with the expectation block"),
    _c("oracle", "anomaly+laws+expectation", "anomaly", "described", ("candidates", "expectation"),
       description="Anomaly on the description, with the three candidate laws and the expectation block"),
    _c("cueing", "anomaly+laws", "anomaly", blocks=("candidates",), description="Anomaly with the three candidate laws"),
    _c("cueing", "anomaly+distractors", "anomaly", blocks=("distractors",), description="Anomaly with the two distractor laws alone"),
    _c("cueing", "anomaly+expectation", "anomaly", blocks=("expectation",), description="Anomaly with the expectation block"),
    _c("cueing", "anomaly+laws+expectation", "anomaly", blocks=("candidates", "expectation"),
       description="Anomaly with the three candidate laws and the expectation block"),
    _c("cueing", "law+expectation", "law", blocks=("expectation",), description="Law with the expectation block"),
    _c("cueing", "form+expectation", "form", blocks=("expectation",), description="Form with the expectation block"),
    _c("where-to-look", "anomaly+pointing", "anomaly", blocks=("pointing",), description="Anomaly with the pointing block"),
    _c("where-to-look", "anomaly+laws+pointing", "anomaly", blocks=("candidates", "pointing"),
       description="Anomaly with the three candidate laws and the pointing block"),
    _c("verdict", "form+verdict", "form", blocks=("verdict",), scope="counterfactual",
       description="Form told that the scene is inconsistent and that the law asked about differs"),
    _c("verdict", "deduction", "deduction", "none", scope="counterfactual",
       description="the deduction probe: told the image's form of the law, what the scene would look like"),
    _c("knowledge-probe", "knowledge", "knowledge", "none", scope="phenomenon",
       description="the knowledge probe, once per phenomenon"),
    _c("observation-probe", "observation", "observation", description="the observation probe, once per image"),
    _c("observation-probe", "observation+context", "observation", scope="counterfactual",
       description="the observation probe with the whole instruction and the context, counterfactual images only"),
)
CELLS = {(c.setting, c.name): c for c in _CELLS}
SETTINGS = tuple(dict.fromkeys(c.setting for c in _CELLS))


def cells_of(setting: str) -> list[Cell]:
    if setting not in SETTINGS:
        raise SystemExit(f"unknown setting {setting}; one of {', '.join(SETTINGS)}")
    return [c for c in _CELLS if c.setting == setting]


def get_cell(setting: str, name: str) -> Cell:
    try:
        return CELLS[(setting, name)]
    except KeyError:
        raise SystemExit(f"{setting} has no cell {name}; one of {', '.join(c.name for c in cells_of(setting))}") from None


# ---------------------------------------------------------------- the scene card as the cells read it


def norm(a) -> str:
    return canonical(str(a or "")).strip().lower()


def load_card(ws: Path, phen_id: str) -> dict:
    return read_json(Workspace(ws).run(phen_id) / F_SCENE)


def hit_cause(p: dict, h: dict) -> str:
    """The cause of one real case a menu entry matches: an exception's own cause when the case names one, else the
    cause written with the case."""
    ex = {e.get("id"): e for e in (p.get("exceptions") or {}).get("items") or []}
    case = (h.get("case") or "").strip()
    return ((ex[case].get("cause") if case in ex else h.get("cause")) or "").strip()


def card_view(card: dict) -> dict:
    """The card's menu as this image's design has it: the derived eligibility merged in and the high-x and low-x
    sides turned into the sides of the picture."""
    ph = card["phenomenon"]
    p, dv = {k: v for k, v in ph.items() if k != "derived"}, ph["derived"]
    menu = [{**m, "hits": [{**h, "cause": hit_cause(p, h)} for h in m.get("hits") or []], "eligible": dv["menu"][m["id"]]["eligible"],
             "needs_exclusion": dv["menu"][m["id"]]["needs_exclusion"], "eligibility_note": dv["menu"][m["id"]]["why"]}
            for m in p["menu"]]
    view = {"law": p["law"], "menu": menu, "routes": p["routes"], "values_needed": p["values_needed"],
            "sided_questions": [q["id"] for q in p.get("questionnaire") or [] if q.get("sides")]}
    high = card["reading"].get("x_high_side", "")
    if high not in OPPOSITE:
        return view
    sub = {"high-x side": high, "low-x side": OPPOSITE[high]}

    def turn(entries: list[dict], key: str) -> list[dict]:
        return [{**e, key: [sub.get(norm(a), a) for a in e.get(key) or []]} for e in entries]

    return {**view, "menu": [{**m, "predicted": turn(m.get("predicted") or [], "allowed"), "look": turn(m.get("look") or [], "answers")}
                             for m in view["menu"]]}


def target_questions(card: dict) -> list[dict]:
    """The whole-picture questions the menu predicts answers to, in questionnaire order, each with the real
    image's reading and its options (unclear left out)."""
    predicted = {e["q"] for m in card["phenomenon"]["menu"] for e in m.get("predicted") or []}
    facts = {f["id"]: f for f in card["original_image"]["reading"]["facts"]}
    return [{"id": q["id"], "question": q["question"], "options": [o for o in q["options"] if norm(o) != UNCLEAR],
             "real": facts[q["id"]]["answer"]}
            for q in card["phenomenon"]["questionnaire"] if q["id"] in predicted and q["id"] in facts and q["kind"] == "whole"]


def world_answers(card: dict, cardv: dict, cid: str) -> dict[str, str]:
    """How the scene looks in one version, question by question: the real image's reading for the real version; a
    drawn version's change list over that reading; a version never drawn, the answers its menu entry allows."""
    cand = next(c for c in card["candidates"] if c["id"] == cid)
    menu = {m["id"]: m for m in cardv["menu"]}
    out = {}
    for t in target_questions(card):
        real = t["real"] if norm(t["real"]) != UNCLEAR else NOT_CLEAR
        if cand["is_real"]:
            out[t["id"]] = real
        elif cand.get("changes"):
            out[t["id"]] = next((ch["to"] for ch in cand["changes"] if ch["fact"] == t["id"]), real)
        else:
            allowed = next((e["allowed"] for e in menu[cand["menu_id"]].get("predicted") or [] if e["q"] == t["id"]), None)
            out[t["id"]] = " or ".join(allowed) if allowed else real
    return out


def judged_questions(pkg: dict, card: dict) -> tuple[list[dict], dict[str, list[str]], dict[str, str]]:
    """The target questions that judge forms on this image, the answers the real form allows on each, and the real
    image's reading. Left out: a question the image does not read clearly; one the design's real check set aside
    (the image reads it outside the real form's answers, so it judges no form here); and one on which no drawn
    counterfactual form allows an answer the real form does not (it cannot tell the worlds apart). The allowed
    answers are the card's menu, its high-x and low-x sides turned into the picture's."""
    cardv = card_view(card)
    real_ans = world_answers(card, cardv, real_candidate(pkg))
    aside = set((card.get("traces") or {}).get("set_aside") or [])
    menu = {m["id"]: m for m in cardv["menu"]}
    real_menu = next(c for c in card["candidates"] if c["is_real"])["menu_id"]
    allowed = {e["q"]: e["allowed"] for e in menu[real_menu].get("predicted") or []}
    live = [c for c in card["candidates"] if not c["is_real"] and (pkg["gold"].get(c["id"]) or {}).get("live")]
    cf_allowed = [{e["q"]: set(e["allowed"]) for e in menu[c["menu_id"]].get("predicted") or []} for c in live]

    def tells(q: str) -> bool:
        return any(q in a and a[q] - set(allowed.get(q) or []) for a in cf_allowed)

    qs = [t for t in target_questions(card) if real_ans[t["id"]] != NOT_CLEAR and t["id"] not in aside and tells(t["id"])]
    if not qs:
        raise SystemExit(f"{pkg['phenomenon_name_id']}: no target question tells the real form from a drawn counterfactual one")
    return qs, allowed, real_ans


# ---------------------------------------------------------------- the text of a cell


def cell_text(pkg: dict, card: dict, cid: str, setting: str, name: str) -> str:
    """The text a cell sends with one image (cid) of the phenomenon, or in its place."""
    from . import cueing, oracle, probes, verdict

    cell = get_cell(setting, name)
    if cell.question == "knowledge":
        return probes.knowledge_text(pkg, card)
    if cell.question == "observation":
        return probes.observation_text(pkg, card, with_context=cell.name == "observation+context")
    if cell.question == "deduction":
        return verdict.deduction_text(pkg, card, cid)
    make = {"candidates": lambda: cueing.candidate_block(pkg, "all", "CANDIDATES all-three"),
            "distractors": lambda: cueing.candidate_block(pkg, "distractors"),
            "expectation": lambda: cueing.expectation_block(pkg, card), "pointing": lambda: cueing.pointing_block(pkg, card),
            "verdict": lambda: verdict.verdict_block(card)}
    text = U.unit_text(pkg, cell.question, no_context=not cell.context)
    if cell.blocks:
        text = U.after_context(pkg, text, [make[b]() for b in cell.blocks])
    return oracle.described(pkg, card, cid) + "\n\n" + text if cell.shown == "described" else text


def cell_units(ws: Path, pkgs: dict[str, dict], setting: str, name: str) -> list[dict]:
    """What a cell asks: one unit per image (the image's item of the question asked; for a probe, of Anomaly), or one per
    phenomenon for a cell asked once per phenomenon. The cells with blocks and the probes are asked of packages whose
    three questions open with the instruction."""
    cell = get_cell(setting, name)
    out = []
    for phen, pkg in sorted(pkgs.items()):
        need_card = cell.shown == "described" or cell.blocks or cell.question not in QUESTIONS
        card = load_card(ws, phen) if need_card else None
        if need_card and not pkg["text"]["anomaly"].startswith(U.frozen()["instruction"] + "\n\n"):
            raise SystemExit(f"{pkg['phenomenon_name_id']}: its Anomaly text does not open with the instruction")
        if cell.scope == "phenomenon":
            text = cell_text(pkg, card, "", setting, name) if cell.question not in QUESTIONS else U.unit_text(pkg, cell.question, not cell.context)
            out.append(U.make_unit(pkg, "", cell.question, text, None, phenomenon_level="blind" if cell.question in QUESTIONS else ""))
            continue
        images = U.live_images(pkg)
        for cid, image in images.items():
            if cell.scope == "counterfactual" and cid == real_candidate(pkg):
                continue
            text = cell_text(pkg, card, cid, setting, name)
            out.append(U.make_unit(pkg, cid, cell.question, text, image if cell.shown == "image" else None))
    return out
