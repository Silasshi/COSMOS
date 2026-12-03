"""The verdict setting: the model is told that the scene is inconsistent with real-world laws and which law differs
(Form), or told the image's form of the law and asked what the scene would look like (the deduction probe)."""

from __future__ import annotations

import re

from cosmos import mdblocks
from cosmos.paths import PROMPTS_ROOT

from .. import units as U
from . import cells as C
from . import probes

VERDICT_FILE = PROMPTS_ROOT / "evaluation" / "verdict.md"


def law_phrases(card: dict) -> dict[str, str]:
    """The card's y and x phrases, as the Form stem fills them; the two cells that state the law are written for a
    modified relation, not a modified variable."""
    if card["modification"]["class"] == "variable":
        raise SystemExit(f"{card['pair']['phenomenon']}: the verdict states a modified relation; this card modifies the variable")
    law = card["phenomenon"]["law"]
    return {"Y": law["y"]["phrase"], "X": law["x"]["phrase"]}


def verdict_block(card: dict) -> str:
    """The verdict block: the scene is inconsistent, and the law asked about differs."""
    return mdblocks.fill(U.frozen_strings(VERDICT_FILE)["VERDICT"], law_phrases(card), where="verdict")


def deduction_text(pkg: dict, card: dict, cid: str) -> str:
    """The deduction probe of one counterfactual image: the knowledge probe with the image's form of the law stated, in
    the image's Form statement verbatim."""
    s, p, fill = U.frozen_strings(VERDICT_FILE), U.frozen_strings(probes.PROBES_FILE), mdblocks.fill
    statement = U.option_texts(pkg, "form").get(cid)
    if not statement or f"\n{pkg['gold'][cid]['form']}. {statement}\n" not in pkg["text"]["form"]:
        raise SystemExit(f"{pkg['phenomenon_name_id']} {cid}: no Form statement, or not the package's right option")
    qs, _, _ = C.judged_questions(pkg, card)
    ctx = probes.scene_context(pkg, card)
    task, questions, reply = probes.probe_parts(pkg, [{**t, "question": probes.unpictured(t["question"])} for t in qs],
                                                s["U2-ABSTAIN"], p)
    name = re.sub(r"\s*\([^)]*\)$", "", card["pair"]["phenomenon"])
    slots, x = {**law_phrases(card), "STATEMENT": statement}, card["phenomenon"]["law"]["x"]
    if x["type"] == "binary":
        law = fill(s["U2-LAW binary-x"], {**slots, "X_ONE": x["values"][0], "X_TWO": x["values"][1]}, where="deduction law")
    else:
        law = fill(s["U2-LAW ordered-x"], slots, where="deduction law")
    return "\n\n".join([fill(s["U2-LEAD"], {"NAME": name}, where="deduction lead"), ctx, law,
                        fill(s["U2-QUESTION"], {"TASK": task}, where="deduction"), questions, reply])
