"""The knowledge probe and the observation probe.

Each asks, in one call, the questions that judge forms on the phenomenon's image (cells.judged_questions; the questions
of the expectation and pointing blocks), numbered from 1 in the questionnaire's order, each with its options lettered
from A.

  knowledge probe     sends no image and is asked once per phenomenon: what the scene would look like in the real world
                      under the phenomenon's context. It opens with the lead in place of the instruction, since its
                      world is the real one. The context is the phenomenon's context block, followed, as lines of the
                      same block, by what the picture would have shown of the conditions: the values of x where the
                      image shows them, and the side where x is highest wherever the card records it. With no picture to
                      refer to, "the picture" and "the original image" in a question or an x line read "the scene". An answer
                      is right when the real form allows it (the card's menu, its high-x and low-x sides turned into
                      the picture's), not only when it is the image's reading.
  observation probe   sends the image and no context and is asked once per image: what the scene in the image looks
                      like. It opens with the instruction without its last sentence, which speaks of the context the
                      probe does not give. With the context, it is opened by the whole instruction and the phenomenon's
                      context block, as Anomaly gives them.

Options. Each option is the questionnaire's option as a sentence (its first letter a capital, a full stop added where
it has none), "unclear" left out; the options are in the phenomenon's own order, the same in both probes (sorted by the
SHA-256 of "<phenomenon id>:<question id>:<option>"), and the probe's abstain option comes last.
"""

from __future__ import annotations

import re

from cosmos import mdblocks
from cosmos.io import sha256_text
from cosmos.paths import PROMPTS_ROOT

from .. import units as U
from . import cells as C
from . import oracle

PROBES_FILE = PROMPTS_ROOT / "evaluation" / "prompt10-11-probes.md"
CANNOT_DETERMINE = "(cannot determine)"      # the abstain option as a reply is read


def shuffled(items: list, salt: str) -> list:
    return sorted(items, key=lambda x: sha256_text(f"{salt}:{x}"))


def probe_options(t: dict, phenomenon_name_id: str) -> list[str]:
    """A probe question's options in the phenomenon's own order, the same in both probes; the abstain option goes last."""
    return shuffled(t["options"], f"{phenomenon_name_id}:{t['id']}")


def unpictured(s: str) -> str:
    """A line written for a reader of the image, as the knowledge probe asks it, with no picture."""
    return re.sub(r"\bthe (picture|photograph)\b", "the scene", s)


def probe_parts(pkg: dict, qs: list[dict], abstain: str, s: dict) -> tuple[str, str, str]:
    """A probe's task line, its numbered questions and its reply format."""
    fill = mdblocks.fill
    out = []
    for n, t in enumerate(qs, 1):
        opts = [o[0].upper() + o[1:] + ("" if o.endswith(".") else ".") for o in probe_options(t, pkg["phenomenon_name_id"])]
        lines = "\n".join(f"{chr(65 + i)}. {o}" for i, o in enumerate(opts + [abstain]))
        out.append(fill(s["QUESTION"], {"N": str(n), "QUESTION": t["question"], "OPTION_LINES": lines}, where=t["id"]))
    example = ", ".join(f"{n}: {s['EXAMPLE-LETTERS'][n - 1]}" for n in range(1, len(qs) + 1))
    one = len(qs) == 1
    return (s["TASK-ONE"] if one else s["TASK-SEVERAL"], "\n\n".join(out),
            fill(s["FORMAT-ONE"] if one else s["FORMAT-SEVERAL"], {"EXAMPLE": example}, where="probe format"))


def scene_context(pkg: dict, card: dict) -> str:
    """The context block followed by the lines of x a reader of the scene is given."""
    xs = oracle.x_sentences(card, "scene")
    return pkg["text"]["context"] + "".join(f"\n- {unpictured(line)}" for k, line in xs.items() if k == "sides" or not oracle.x_from_context(card))


def knowledge_text(pkg: dict, card: dict) -> str:
    """The knowledge probe of one phenomenon."""
    s, fill = U.frozen_strings(PROBES_FILE), mdblocks.fill
    qs, _, _ = C.judged_questions(pkg, card)
    task, questions, reply = probe_parts(pkg, [{**t, "question": unpictured(t["question"])} for t in qs], s["P1-ABSTAIN"], s)
    name = re.sub(r"\s*\([^)]*\)$", "", card["pair"]["phenomenon"])
    return "\n\n".join([fill(s["P1-LEAD"], {"NAME": name}, where="knowledge lead"), scene_context(pkg, card),
                        fill(s["P1-QUESTION"], {"TASK": task}, where="knowledge"), questions, reply])


def instruction_opening() -> str:
    """The instruction without its last sentence, which speaks of the context the observation probe does not give."""
    return " ".join(re.split(r"(?<=\.) ", U.frozen()["instruction"])[:-1])


def observation_text(pkg: dict, card: dict, with_context: bool = False) -> str:
    """The observation probe of one image; its text is the same on every image of the phenomenon."""
    s = U.frozen_strings(PROBES_FILE)
    qs, _, _ = C.judged_questions(pkg, card)
    task, questions, reply = probe_parts(pkg, qs, s["P2-ABSTAIN"], s)
    head = U.frozen()["instruction"] + "\n\n" + pkg["text"]["context"] if with_context else instruction_opening()
    return "\n\n".join([head, mdblocks.fill(s["P2-QUESTION"], {"TASK": task}, where="observation"), questions, reply])


def probe_pick(reply: str, qs: list[dict], phenomenon_name_id: str) -> list[str | None]:
    """The option each question of a probe's reply names, as the option's text folded to lower case (the abstain option
    as CANNOT_DETERMINE), or None where the answer is missing or names no option."""
    m = re.search(r"<answer>(.*?)</answer>", reply or "", re.S)
    got = dict(re.findall(r"(\d+)\s*[:.)]\s*([A-Za-z])\b", m.group(1))) if m else {}
    out = []
    for i, t in enumerate(qs, 1):
        opts = probe_options(t, phenomenon_name_id) + [CANNOT_DETERMINE]
        letter = (got.get(str(i)) or "").upper()
        k = ord(letter) - 65 if letter else -1
        out.append(opts[k].casefold() if 0 <= k < len(opts) else None)
    return out


def folded(answers: dict) -> dict:
    """Answers compared without case: the card's reading may differ from the option's spelling only in case."""
    return {q: [a.casefold() for a in v] if isinstance(v, list) else v.casefold() for q, v in answers.items()}


def expected(pkg: dict, card: dict) -> dict:
    """What a probe's answers are held to: the questions it asks, the answers the real form allows on each (for the
    knowledge probe), and per live image the image's own answer on each question (for the observation probe)."""
    qs, allowed, real_ans = C.judged_questions(pkg, card)
    cardv = C.card_view(card)
    live = [c for c, g in pkg["gold"].items() if g.get("live")]
    return {"questions": qs, "allowed": folded(allowed), "real": folded(real_ans),
            "worlds": {c: folded(C.world_answers(card, cardv, c)) for c in live}}
