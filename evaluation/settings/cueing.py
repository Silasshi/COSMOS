"""The blocks that cue what the model may know: the expectation block, the pointing block and the lists of candidate
laws, each set between the context block and the question.

Each block lists the questions that judge forms on the phenomenon's image (see cells.judged_questions), in the
questionnaire's order. With both a list of candidate laws and another block, the list comes first. Real images receive
a block exactly as counterfactual ones do.

  expectation   says how this scene looks in the real world under the stated conditions: the real image's reading of
                each question, which is the real version of this very scene; it does not claim that the laws always
                give these particular answers.
  pointing      names the same questions and gives no answer: where to look, without what the real world shows there.
  candidates    the law question's law options in the order of their letters: all three, or the two
                distractors alone.
"""

from __future__ import annotations

from cosmos import mdblocks
from cosmos.paths import PROMPTS_ROOT

from .. import units as U
from . import cells as C

EXPECTATION_FILE = PROMPTS_ROOT / "evaluation" / "prompt12-knowledge-cueing.md"
CANDIDATES_FILE = PROMPTS_ROOT / "evaluation" / "candidate-laws.md"


def candidate_block(pkg: dict, which: str, section: str = "CANDIDATES") -> str:
    """The list of candidate laws, under the lead of section: the law question's law options in the order of
    their letters, all three or the two distractors alone."""
    texts, letters = U.option_texts(pkg, "law"), pkg["letters"]["law"]
    laws = [k for k in sorted(letters, key=letters.get) if k not in (U.NO_LAW, U.ABSTAIN["law"]) and (which == "all" or k != U.TESTED)]
    return mdblocks.fill(U.frozen_strings(CANDIDATES_FILE)[section],
                         {"LAW_LINES": "\n".join(f"- {texts[k]}" for k in laws)}, where=f"{pkg['phenomenon_name_id']} candidates")


def expectation_block(pkg: dict, card: dict) -> str:
    s, fill = U.frozen_strings(EXPECTATION_FILE), mdblocks.fill
    qs, _, real = C.judged_questions(pkg, card)
    lines = [fill(s["EXPECTATION-LINE"], {"QUESTION": t["question"], "ANSWER": real[t["id"]]}, where=t["id"]) for t in qs]
    return fill(s["EXPECTATION"], {"LINES": "\n".join(f"- {line}" for line in lines)}, where=f"{pkg['phenomenon_name_id']} expectation")


def pointing_block(pkg: dict, card: dict) -> str:
    qs, _, _ = C.judged_questions(pkg, card)
    return mdblocks.fill(U.frozen_strings(EXPECTATION_FILE)["POINTING"], {"LINES": "\n".join(f"- {t['question']}" for t in qs)},
                         where=f"{pkg['phenomenon_name_id']} pointing")
