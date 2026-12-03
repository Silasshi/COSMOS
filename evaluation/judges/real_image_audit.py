"""The check of the real images by two coders of different companies, each blind to the other.

Some real images are called inconsistent with real-world laws by most of the evaluated models on Anomaly or Law. Two
parts decide whether the image or the models are at fault:

  items        a phenomenon whose real image many models call inconsistent, and control phenomena no model calls
               inconsistent: the coder sees every image of the phenomenon and the answer key's account of the
               counterfactual ones, and judges the real image by the question's own definition (Item Template).
  explanations a sample of the real-image "inconsistent" answers of some models: the coder sees the real image, the text
               and the explanation, not the key, and codes whether the explanation misreads the image, finds a valid
               conflict, misapplies a law, or is none of these (Explanation Template). A coder never reads the
               explanations of a model of its own company.
"""

from __future__ import annotations

import random
import re
from collections import Counter
from pathlib import Path

from cosmos import ask
from cosmos.mdblocks import fill
from cosmos.io import read_json_or_none, stamp, write_json
from cosmos.paths import PROMPTS_ROOT
from cosmos.prompts import load_prompt
from cosmos.schema import S, obj, register

from .. import units as U
from . import explanations as E

PROMPT = PROMPTS_ROOT / "evaluation" / "real-image-audit.md"
STEP_ITEM, STEP_EXPLANATION = "real-image-audit-item", "real-image-audit-explanation"
VERDICTS, CAUSES, REMEDIES = ("consistent", "inconsistent", "doubtful"), ("context", "image"), ("context", "redo")
CODES = ("misread", "valid conflict", "wrong physics", "other")
LEAST = 8                      # of the evaluated models calling the real image inconsistent: a contested phenomenon
register(STEP_ITEM, obj({"verdict": S, "cause": S, "quote": S, "remedy": S, "reason": S}))
register(STEP_EXPLANATION, obj({"code": S, "quote": S, "reason": S}))


def flat(s: str) -> str:
    return " ".join(s.split())


def alarm(q: str, letter: str | None, pkg: dict) -> bool:
    """The real image called inconsistent: Anomaly "inconsistent"; Law any option but "no law needs to differ" (a listed law
    or "a law not listed here")."""
    L = pkg["letters"][q]
    if q == "anomaly":
        return letter == L["inconsistent"]
    return letter is not None and letter != L["no-law"] and letter in L.values()


def draw(pkgs: dict[str, dict], flags: dict[str, dict[str, list[str]]], n_control: int, seed: int, least: int = LEAST) -> list[dict]:
    """The items: the phenomena whose real image at least `least` models call inconsistent on Anomaly or Law, and n_control
    drawn from those no model calls inconsistent on either. flags: question (anomaly, law) -> phenomenon -> the models that call
    its real image inconsistent."""
    on = {q: sorted(p for p, ms in flags[q].items() if len(ms) >= least) for q in ("anomaly", "law")}
    contested = sorted(set(on["anomaly"]) | set(on["law"]))
    quiet = sorted(p for p in pkgs if not flags["anomaly"].get(p) and not flags["law"].get(p))
    controls = sorted(random.Random(seed).sample(quiet, n_control))
    return [{"part": "item", "unit": p, "group": "contested" if p in contested else "control", "on": [q for q in ("anomaly", "law") if p in on[q]]}
            for p in contested + controls]


def slots_for_item(pkg: dict, card: dict, real: str, given: str, opts: dict) -> dict:
    """The Item Template's slots. opts: the Law and Form options by letter, as delivered ({"law": {...}, "form": {...}})."""
    L = pkg["letters"]
    paras = []
    for k, c in enumerate([c for c in U.live_images(pkg) if c != real], 2):
        paras.append(fill(E.KEY["COUNTERFACTUAL"], {"K": str(k), "FORM": opts["form"][L["form"][c]], "DIFFERENCES": E.differences(card, real, c)},
                          where="counterfactual"))
    return {"given": given, "law": opts["law"][L["law"]["tested"]], "real_form": opts["form"][L["form"][real]],
            "counterfactuals": "\n\n".join(paras)}


def check_item(given: str):
    def check(p: dict) -> list[str]:
        v, cause, quote, remedy = (p.get(k, "").strip() for k in ("verdict", "cause", "quote", "remedy"))
        errs = []
        if v not in VERDICTS:
            return [f"verdict must be one of {list(VERDICTS)}"]
        if v == "consistent":
            if cause or quote or remedy:
                errs.append('with the verdict "consistent", cause, quote and remedy are empty')
        else:
            if cause not in CAUSES:
                errs.append(f"cause must be one of {list(CAUSES)}")
            if remedy not in REMEDIES:
                errs.append(f"remedy must be one of {list(REMEDIES)}")
            if cause == "context" and (not quote or flat(quote).lower() not in flat(given).lower()):
                errs.append('with cause "context", the quote must be a stated condition, or a part of one, as the text words it')
            if cause == "image" and quote:
                errs.append('with cause "image", the quote is empty')
        if not p.get("reason", "").strip():
            errs.append("reason is empty")
        return errs
    return check


def check_explanation(explanation: str):
    def check(p: dict) -> list[str]:
        code, quote = p.get("code", "").strip(), p.get("quote", "").strip()
        if code not in CODES:
            return [f"code must be one of {list(CODES)}"]
        errs = []
        if code != "other" and (not quote or flat(quote).lower() not in flat(explanation).lower()):
            errs.append("the quote must appear in the explanation")
        if not p.get("reason", "").strip():
            errs.append("reason is empty")
        return errs
    return check


def code(ws: Path, root: Path, out: Path, pkg: dict, card: dict, unit: dict, coder: dict, records: dict[str, dict]) -> dict:
    """One unit coded by one coder (a dict with id, channel, model, effort) -> <out>/record.json. records: for an item, the
    evaluated model's records of the real image (Law and Form, to read the options as delivered; Anomaly for the text
    given); for an explanation, the record of the answer coded (anomaly)."""
    done = read_json_or_none(out / "record.json")
    if done and not done["check_errors"] and done["reader"] == coder:
        return done
    real = U.real_candidate(pkg)
    by_cand = U.live_images(pkg)
    given = records["anomaly"]["user_text"].split(E.FORMAT, 1)[0].strip()
    if flat(given) not in flat(pkg["text"]["anomaly"]):
        raise SystemExit(f"{pkg['phenomenon_name_id']}: the record's text is not the package's")
    if unit["part"] == "explanation":
        explanation = E.explanation_of(records["anomaly"].get("output_text"))
        slots, images, template, step = ({"given": given, "explanation": explanation}, [U.jpeg_copy(ws, by_cand[real], root)[0]],
                                         "Explanation Template", STEP_EXPLANATION)
        check = check_explanation(explanation)
    else:
        opts = {q: E.options(records[q]["user_text"]) for q in ("law", "form")}
        slots, template, step = slots_for_item(pkg, card, real, given, opts), "Item Template", STEP_ITEM
        images = [U.jpeg_copy(ws, by_cand[c], root)[0] for c in [real, *[c for c in by_cand if c != real]]]
        check = check_item(given)
    payload, errs = ask.ask(out, step, PROMPT, slots, images, check, reader=coder, template=template, tag=unit["unit"])
    rec = {**unit, "coder": coder["id"], "reader": coder, "prompt_version": load_prompt(PROMPT, template).version, "template": template,
           "images": [p.name for p in images], "payload": payload, "check_errors": errs, "checked": stamp()}
    write_json(out / "record.json", rec)
    return rec


def kappa_of(pairs: list[tuple[str, str]]) -> tuple[float | None, int, int]:
    """Cohen's kappa, agreement count, n; kappa is undefined (None) when both coders give one and the same label to every
    unit."""
    n = len(pairs)
    agree = sum(a == b for a, b in pairs)
    pa, pb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(pa[k] * pb[k] for k in set(pa) | set(pb)) / n ** 2
    return ((agree / n - pe) / (1 - pe) if pe < 1 else None), agree, n


def summarize(recs: dict[tuple[str, str], dict], units: list[dict], coders: tuple[str, str]) -> dict:
    """Per group of items: each coder's verdicts, how many phenomena both or either flag (a verdict other than consistent),
    and the agreement on flagged or not; per model of the explanations, the codes of each coder. recs: (unit, coder) ->
    payload."""
    a, b = coders
    notc = lambda u, c: recs[u["unit"], c]["verdict"].strip() != "consistent"  # noqa: E731
    out = {}
    for group in ("contested", "control"):
        us = [u for u in units if u["part"] == "item" and u["group"] == group]
        if not us:
            continue
        k = kappa_of([(str(notc(u, a)), str(notc(u, b))) for u in us])
        out[group] = {"units": len(us), "both flag": sum(notc(u, a) and notc(u, b) for u in us),
                      "either flags": sum(notc(u, a) or notc(u, b) for u in us),
                      "kappa, consistent or not": [None if k[0] is None else round(k[0], 3), k[1], k[2]]}
    return out
