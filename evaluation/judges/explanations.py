"""Judges of the explanations the evaluated models write after their answers.

Two tasks, on the counterfactual images:

  correct   a correct answer's explanation, read against the answer key (Prompt 13): which part of the image it relies
            on, how it describes the feature the image changes, what it says of where x is higher or lower, and whether
            it only restates an option. The four fields give a category (right reason and the ways of not being one).
  wrong     an answer that keeps the real-world form of the law or declines to decide (Anomaly "consistent" or "cannot
            determine", Law "no law needs to differ" or none of these, Form the real form or none of these), coded
            into one of seven categories after Chinn and Brewer's taxonomy of responses to anomalous data (Prompt 14).

The judge is given the answer key in words (the law and its two forms, the derivation, what this image and the real
image show on each visual question, where they differ, and the correct option of each question), and the text the
respondent received. It is never the model that wrote the explanation, nor, with two judges, from that model's company.
"""

from __future__ import annotations

import re
from pathlib import Path

from cosmos import ask, scoring
from cosmos.mdblocks import fill
from cosmos.io import read_json, read_json_or_none, stamp, write_json
from cosmos.paths import F_CHANGE_LISTS, PROMPTS_ROOT, Workspace
from cosmos.prompts import load_prompt
from cosmos.schema import S, obj, register

from .. import units as U
from ..settings import cells as C
from ..settings import oracle

CORRECT_PROMPT = PROMPTS_ROOT / "evaluation" / "prompt13-judge-correct.md"
WRONG_PROMPT = PROMPTS_ROOT / "evaluation" / "prompt14-judge-real-world.md"
TASKS = {"correct": ("reason-check", CORRECT_PROMPT, "correct"), "wrong": ("anomaly-response", WRONG_PROMPT, "wrong")}
VALUES = {"evidence": ("derived feature", "another feature", "none"), "described": ("as shown", "as real", "unspecified"),
          "variable": ("agrees", "contradicts", "none"), "restates": ("yes", "no")}
NO_QUOTE = ("none", "no", "unspecified")
CATEGORIES = ("not mentioned", "read as real", "reinterpretation", "theory change", "rejection", "undecided", "unclear")
KEY = U.frozen_strings(U.ANSWER_KEY_FILE)
SETTINGS = {"text": KEY["JUDGE-IMAGES text"], "images": KEY["JUDGE-IMAGES images"]}
FORMAT = "\n\nRespond in exactly this format"
EXPLANATION_RE = re.compile(r"<explanation>(.*?)</explanation>", re.IGNORECASE | re.DOTALL)
CELL = {"anomaly": "anomaly", "law": "law", "form": "form"}
register("reason-check", obj({f: S for k in VALUES for f in (k, f"{k}_quote")}))
register("anomaly-response", obj({"category": S, "quote": S}))


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def explanation_of(reply: str) -> str:
    m = EXPLANATION_RE.search(reply or "")
    return " ".join(m.group(1).split()) if m else ""


def options(text: str) -> dict[str, str]:
    """letter -> option sentence, as delivered."""
    block = text.split("\n\nOptions:\n", 1)[1].split("\n\n", 1)[0]
    return dict(line.split(". ", 1) for line in block.split("\n"))


def differences(card: dict, real: str, cid: str) -> str:
    """The card's target questions on which this image's world and the real one answer differently, both answers."""
    cardv = C.card_view(card)
    qs = {t["id"]: t["question"] for t in C.target_questions(card)}
    real_w, this = C.world_answers(card, cardv, real), C.world_answers(card, cardv, cid)
    lines = [fill(KEY["DIFFERENCE"], {"QUESTION": qs[q], "REAL": real_w.get(q, C.NOT_CLEAR), "THIS": a}, where="difference")
             for q, a in this.items() if real_w.get(q) != a]
    return "\n".join(lines) or KEY["NO-DIFFERENCE"]


def task_of(pkg: dict, real: str, cid: str, q: str, letter: str | None) -> str | None:
    """Which judge an answer goes to: "correct" for the gold, "wrong" for an answer that keeps the real world's form or
    declines to decide, else None (another form or another law is not judged)."""
    L = pkg["letters"][q]
    keep = ({L["consistent"], L["cannot-determine"]} if q == "anomaly" else {L["no-law"], L["nota"]} if q == "law"
            else {pkg["gold"][real]["form"], L["nota"]})
    return "correct" if letter == pkg["gold"][cid][q] else "wrong" if letter in keep else None


def slots_and_images(ws: Path, root: Path, pkg: dict, card: dict, unit: dict, records: dict[str, dict], setting: str = "text") -> tuple[dict, list[Path]]:
    """The slots of the judge's prompt for one answer. unit: {"model", "q", "task", "candidate_id", "real", "letter",
    "phen_id"}; records: the model's call record of each question on this image (anomaly, law, form), by question."""
    cid, real = unit["candidate_id"], unit["real"]
    own = records[unit["q"]]
    if FORMAT not in own["user_text"]:
        raise SystemExit(f"{unit['phen_id']} {unit['q']}: no response-format lines in the text sent")
    given = own["user_text"].split(FORMAT, 1)[0].strip()
    opts = {q: options(r["user_text"]) for q, r in records.items()}
    explanation = explanation_of(own.get("output_text"))
    if scoring.letter_of(own.get("output_text")) != unit["letter"] or not explanation:
        raise SystemExit(f"{unit['phen_id']} {unit['q']}: the reply is not the one drawn, or has no explanation")
    L = pkg["letters"]
    reasoning = read_json(Workspace(ws).run(unit["phen_id"]) / F_CHANGE_LISTS)
    chain = next(c for c in reasoning["payload"]["counterfactuals"] if c["id"] == cid)
    lines = lambda c: oracle.described(pkg, card, c).split("\n", 1)[1]   # noqa: E731  (without the line that says the image is not attached)
    gold = {q: f"{pkg['gold'][cid][q]}. {opts[q][pkg['gold'][cid][q]]}" for q in CELL}
    slots = {"images": SETTINGS[setting], "given": given, "answer": f"{unit['letter']}. {opts[unit['q']][unit['letter']]}",
             "verdict": TASKS[unit["task"]][2], "law": opts["law"][L["law"]["tested"]], "real_form": opts["form"][L["form"][real]],
             "form": opts["form"][L["form"][cid]], "steps": "\n".join(f"{n}. {s}" for n, s in enumerate(chain["steps"], 1)),
             "shown": lines(cid), "real_shown": lines(real), "differences": differences(card, real, cid),
             "gold_anomaly": gold["anomaly"], "gold_law": gold["law"], "gold_form": gold["form"], "explanation": explanation}
    if unit["task"] == "correct":                       # only this judge asks about x
        slots["x"] = card["phenomenon"]["law"]["x"]["phrase"]
    images = []
    if setting == "images":
        by_cand = U.live_images(pkg)
        images = [U.jpeg_copy(ws, by_cand[c], root)[0] for c in (cid, real)]
    return slots, images


def check_correct(text: str):
    def check(p: dict) -> list[str]:
        errs = []
        for k, allowed in VALUES.items():
            v = p.get(k, "").strip().lower()
            if v not in allowed:
                errs.append(f"{k} must be one of {list(allowed)}")
            elif v not in NO_QUOTE:
                quote = p.get(f"{k}_quote", "")
                if not quote.strip():
                    errs.append(f"{k}: give the supporting quote")
                elif norm(quote).strip('"\'') not in norm(text):
                    errs.append(f"{k}_quote must be copied from the explanation")
        if p.get("evidence", "").strip().lower() != "derived feature" and p.get("described", "").strip().lower() != "unspecified":
            errs.append('described must be "unspecified" when evidence is not "derived feature"')
        return errs
    return check


def check_wrong(text: str):
    def check(p: dict) -> list[str]:
        c, quote = p.get("category", "").strip().lower(), p.get("quote", "")
        if c not in CATEGORIES:
            return [f"category must be one of {list(CATEGORIES)}"]
        if c != "not mentioned" and not quote.strip():
            return ["give the supporting quote"]
        if quote.strip() and norm(quote).strip('"\'') not in norm(text):
            return ["the quote must be copied from the explanation"]
        return []
    return check


def judge(ws: Path, root: Path, out: Path, pkg: dict, card: dict, unit: dict, records: dict[str, dict], reader: dict,
          setting: str = "text") -> dict:
    """One answer judged by one reader (a dict with id, channel, model, effort) -> <out>/record.json; a record with no check
    error on file is kept."""
    done = read_json_or_none(out / "record.json")
    if done and not done["check_errors"] and done["reader"] == reader:
        return done
    step, prompt, _ = TASKS[unit["task"]]
    slots, images = slots_and_images(ws, root, pkg, card, unit, records, setting)
    check = (check_correct if unit["task"] == "correct" else check_wrong)(slots["explanation"])
    payload, errs = ask.ask(out, step, prompt, slots, images, check, reader=reader, tag=f"{unit['phen_id']}-{unit['candidate_id']}-{unit['q']}")
    rec = {**unit, "setting": setting, "reader": reader, "prompt_version": load_prompt(prompt).version,
           "explanation": slots["explanation"], "differences": slots["differences"], "payload": payload, "check_errors": errs,
           "checked": stamp()}
    write_json(out / "record.json", rec)
    return rec


def category(payload: dict) -> str:
    """The category of a judged answer: for "correct", the one the four fields give; for "wrong", the coded category."""
    if "category" in payload:
        return payload["category"].strip().lower()
    f = {k: payload.get(k, "").strip().lower() for k in VALUES}
    if "unresolved" in (f["evidence"], f["restates"]) or "unread" in f.values():
        return "unresolved"
    if f["restates"] == "yes" or f["evidence"] == "none":
        return "no image feature"
    if f["evidence"] == "another feature":
        return "another feature"
    if f.get("described") == "as real":
        return "derived feature, described as real"
    if f["variable"] == "contradicts":
        return "derived feature, x contradicted"
    return "right reason" if f["variable"] != "unresolved" else "derived feature, x unresolved"


def merged(recs: dict[str, dict]) -> dict:
    """Each field from the judges that read the explanation: their common answer, or unresolved (unread when no judge
    read it)."""
    ok = {c: r["payload"] for c, r in recs.items() if not r["check_errors"]}
    out = {}
    for k in VALUES:
        vals = {p.get(k, "").strip().lower() for p in ok.values()}
        out[k] = vals.pop() if len(vals) == 1 else ("unresolved" if vals else "unread")
    return out
