"""The oracle description: what an image shows, written out in its place (the setting that sends no image).

Where the original image itself shows x (the card's reading does not take x from the context), the x lines come
first: the values of x the image shows, then, where the card records it, the side where x is highest; a threshold is
not given, since placing a value on its side is reasoning rather than sight. Then one line per whole-image target
question of the card's questionnaire, in its order, with this image's answer: the real image's reading on the real
image, and on a drawn counterfactual image its change list over that reading. A question is left out only where every
live image of the phenomenon reads it as not clear, so the images of a phenomenon are described in the same lines and
differ only in their answers. The description is assembled from the scene card; no model writes it.
"""

from __future__ import annotations

from cosmos import mdblocks
from cosmos.paths import PROMPTS_ROOT

from .. import units as U
from . import cells as C

DESCRIPTION_FILE = PROMPTS_ROOT / "evaluation" / "prompt09-oracle-description.md"


def strings() -> dict[str, str]:
    return U.frozen_strings(DESCRIPTION_FILE)


def x_sentences(card: dict, where: str) -> dict[str, str]:
    """What the card's reading says of x in this image: its values ("values") and the side where it is highest
    ("sides"); where is "image" or "scene"."""
    s, fill = strings(), mdblocks.fill
    law, rd = card["phenomenon"]["law"], card["reading"]
    x, vals, out = law["x"]["phrase"], law["x"].get("values") or [], {}
    shown = [v["value"] for v in rd.get("x_values") or []]
    if shown:
        out["values"] = fill(s["X-VALUES"], {"WHERE": where, "X": x, "VALUES": "; ".join(shown)}, where="x values")
    hs = rd.get("x_high_side") or ""
    if hs in C.OPPOSITE:
        two = law["x"]["type"] == "binary" and len(vals) == 2
        out["sides"] = fill(s["X-SIDES binary-x" if two else "X-SIDES ordered-x"],
                            {"WHERE": where, "X": x, "SIDE": hs, "OPPOSITE": C.OPPOSITE[hs],
                             **({"VALUE_ONE": vals[0], "VALUE_TWO": vals[1]} if two else {})}, where="x sides")
    return out


def x_from_context(card: dict) -> bool:
    return (card["reading"].get("x_route") or {}).get("source") == "context"


def described(pkg: dict, card: dict, cid: str) -> str:
    """What one image shows, in place of the image."""
    s, fill = strings(), mdblocks.fill
    cardv = C.card_view(card)
    live = [c for c, g in pkg["gold"].items() if g.get("live")]
    worlds = {c: C.world_answers(card, cardv, c) for c in live}
    qs = {t["id"]: t["question"] for t in C.target_questions(card)}
    lines = [] if x_from_context(card) else list(x_sentences(card, "image").values())
    lines += [fill(s["SEEN"], {"QUESTION": qs[q], "ANSWER": worlds[cid][q]}, where=f"{pkg['phenomenon_name_id']} {q}")
              for q in worlds[cid] if any(worlds[c][q] != C.NOT_CLEAR for c in live)]
    return fill(s["DESCRIPTION"], {"LINES": "\n".join(f"- {line}" for line in lines)}, where=f"{pkg['phenomenon_name_id']} {cid} description")
