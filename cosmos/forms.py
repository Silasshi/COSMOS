"""The forms of a scientific law, their modifications, and the fixed rule sentences.

A law is described by its qualitative form (how y goes with x). A modification turns the real form
into another form (a counterfactual form). The frozen sentence that states each form among the
options of the Form question lives in the Form prompt file; the first sentences below are the
frozen templates of the explanation a person reads about one phenomenon: the law, and each
counterfactual form it can be drawn in.
"""

from __future__ import annotations

import re

F_FORMS = (
    "monotonic-increasing", "monotonic-decreasing", "constant",
    "single-peak", "single-valley", "step-up", "step-down",
    "saturating-increase", "saturating-decrease",
)
THRESHOLD_FORMS = ("step-up", "step-down", "saturating-increase", "saturating-decrease")
PEAK_FORMS = ("single-peak", "single-valley")
SUBTYPES = ("none", "reverse", "flatten", "switch-off", "peak", "swap-variable")

# Reversal (the first column of the table of counterfactual forms): the form a real form is turned into
# when y changes with x in the opposite direction.
REVERSAL = {
    "monotonic-increasing": "monotonic-decreasing", "monotonic-decreasing": "monotonic-increasing",
    "saturating-increase": "saturating-decrease", "saturating-decrease": "saturating-increase",
    "single-peak": "single-valley", "single-valley": "single-peak",
    "step-up": "step-down", "step-down": "step-up",
}

# The form as the paper names it.
FORM_LABELS = {
    "monotonic-increasing": "Monotonic increase", "monotonic-decreasing": "Monotonic decrease",
    "saturating-increase": "Saturating increase", "saturating-decrease": "Saturating decrease",
    "single-peak": "Single peak", "single-valley": "Single valley",
    "step-up": "Step up", "step-down": "Step down", "constant": "Constant level",
}

# The first sentence of every form: (subtype, form) -> x kind -> template. An ordered x
# (continuous or discrete) is named; a binary x is named by its two values, x0 the lower and x1 the
# higher. {z} is the variable that takes x's place, {off} the level a switched-off law leaves y at.
# Templates start in lower case and are capitalised where a sentence starts.
_INC = {"ordered": "the larger {x}, the larger {y}.", "binary": "{y} is larger with {x1} than with {x0}."}
_DEC = {"ordered": "the larger {x}, the smaller {y}.", "binary": "{y} is smaller with {x1} than with {x0}."}
_INC_INSTEAD = {"ordered": "the larger {x}, the larger {y} instead.",
                "binary": "{y} is larger with {x1} than with {x0} instead."}
_DEC_INSTEAD = {"ordered": "the larger {x}, the smaller {y} instead.",
                "binary": "{y} is smaller with {x1} than with {x0} instead."}
_SAME = {"ordered": "{y} stays the same whatever {x}.", "binary": "{y} is the same with {x0} and with {x1}."}
_PEAK = {"ordered": "as {x} grows, {y} first rises and then falls."}
_VALLEY = {"ordered": "as {x} grows, {y} first falls and then rises."}
TEMPLATES = {
    ("none", "monotonic-increasing"): _INC,
    ("none", "monotonic-decreasing"): _DEC,
    ("none", "step-up"): {"ordered": "once {x} passes a certain value, {y} jumps up.", "binary": _INC["binary"]},
    ("none", "step-down"): {"ordered": "once {x} passes a certain value, {y} drops sharply.", "binary": _DEC["binary"]},
    ("none", "saturating-increase"): {"ordered": "the larger {x}, the larger {y}, until it levels off."},
    ("none", "saturating-decrease"): {"ordered": "the larger {x}, the smaller {y}, until it levels off."},
    ("none", "single-peak"): _PEAK,
    ("none", "single-valley"): _VALLEY,
    ("none", "constant"): _SAME,
    ("reverse", "monotonic-increasing"): _INC_INSTEAD,
    ("reverse", "monotonic-decreasing"): _DEC_INSTEAD,
    ("reverse", "step-down"): {"ordered": "once {x} passes a certain value, {y} drops sharply instead.",
                               "binary": _DEC_INSTEAD["binary"]},
    ("reverse", "step-up"): {"ordered": "once {x} passes a certain value, {y} jumps up instead.",
                             "binary": _INC_INSTEAD["binary"]},
    ("reverse", "saturating-increase"): {"ordered": "the larger {x}, the larger {y} instead, until it levels off."},
    ("reverse", "saturating-decrease"): {"ordered": "the larger {x}, the smaller {y} instead, until it levels off."},
    ("reverse", "single-peak"): {"ordered": "as {x} grows, {y} first rises and then falls instead."},
    ("reverse", "single-valley"): {"ordered": "as {x} grows, {y} first falls and then rises instead."},
    ("flatten", "constant"): _SAME,
    ("switch-off", "constant"): {"ordered": "whatever {x}, {y} stays at its switched-off level: {off}.",
                                 "binary": "with {x0} and with {x1} alike, {y} stays at its switched-off level: {off}."},
    ("peak", "single-peak"): _PEAK,
    ("peak", "single-valley"): _VALLEY,
}
# swap-variable: y follows another variable z instead of x, in the form given, said with z as an ordered x.
SWAP = "{y} no longer follows {x} but {z}: "
SWAP_FORMS = {form: t for (subtype, form), t in TEMPLATES.items() if subtype == "none"}   # every form a card can name

LABELS = {"law": "■ The law", "forms": "■ What the versions change", "picture": "In the picture: "}
INDENT = "   "


def x_kind(law: dict) -> str:
    return "binary" if law["x"].get("type") == "binary" else "ordered"


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def template(subtype: str, form: str, kind: str) -> str:
    """The frozen first sentence of a form; KeyError for a form no template covers yet."""
    if subtype == "swap-variable":
        return SWAP + SWAP_FORMS[form]["ordered"].replace("{x}", "{z}")
    return TEMPLATES[(subtype, form)][kind]


def to_translate(rec: dict) -> dict:
    """The words of an explanation record that the sentences are filled with."""
    out = {"x": rec["x"], "y": rec["y"], "forms": {f["id"]: {k: f[k] for k in ("picture", "z", "off") if f[k]} for f in rec["forms"]}}
    if rec["values"]:
        out["values"] = {"x0": rec["values"][0], "x1": rec["values"][1]}
    return out


def fill(tmpl: str, w: dict, z: str = "", off: str = "") -> str:
    slots = {"x": w["x"], "y": w["y"], "z": z, "off": off, **(w.get("values") or {})}
    return re.sub(r"\{(x|y|z|off|x0|x1)\}", lambda m: slots.get(m.group(1), ""), tmpl)


def law_sentence(rec: dict, start: bool = True) -> str:
    """The law in the real world; start=False leaves it in lower case to follow a colon."""
    r = rec["real"]
    s = fill(template(r["subtype"], r["form"], rec["x_kind"]), to_translate(rec))
    return _cap(s) if start else s


def form_sentence(rec: dict, form_id: str, start: bool = True) -> str:
    """How the law differs in one form; start=False leaves it in lower case to follow a colon."""
    f = next(x for x in rec["forms"] if x["id"] == form_id)
    s = fill(template(f["subtype"], f["form"], rec["x_kind"]), to_translate(rec), f["z"], f["off"])
    return _cap(s) if start else s


def picture_sentence(rec: dict, form_id: str) -> str:
    return to_translate(rec)["forms"].get(form_id, {}).get("picture", "")


def numbered(rec: dict, form_ids: list[str], form_id: str) -> str:
    """A form's law sentence as the list shows it, behind its number in the list."""
    return f"{form_ids.index(form_id) + 1}. {form_sentence(rec, form_id)}"


def law_block(rec: dict) -> str:
    """The law alone, under its label."""
    return f"{LABELS['law']}\n{law_sentence(rec)}"


def block(rec: dict, form_ids: list[str]) -> str:
    """The explanation as a person reads it: the law, then per form its numbered law sentence and,
    indented on the next line, its picture sentence, a blank line between forms."""
    forms = "\n\n".join(f"{numbered(rec, form_ids, i)}\n{INDENT}{LABELS['picture']}{picture_sentence(rec, i)}" for i in form_ids)
    return f"{law_block(rec)}\n\n{LABELS['forms']}\n{forms}"
