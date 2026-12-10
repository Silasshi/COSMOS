"""What the steps of question design share: the places, the author's decisions, the frozen question strings,
the review record of the edited images, the text of the three questions and the words the checks count.

Everything is written under <workspace>/question-design/runs/<phen_id>/. The design record is read from
scene-design/runs/<phen_id>/scene-card.json, the edited images and the image review from
image-construction/runs/<phen_id>/. A phenomenon is established when the review accepted its real image and
at least one counterfactual image. A candidate whose image was not accepted, or that was never drawn, is
dead: it keeps its option and gets no item. The design record is never written here: the reviewed context
lives in the distractor step's output and every change to it in the change record.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from construction.b_deduction.common import CTX_SOURCES, has_word, stem  # noqa: F401  (re-exported)
from construction.b_deduction.image_reading import shown_facts  # noqa: F401  (re-exported)
from cosmos import mdblocks, records, vocab
from cosmos.canonical import canonical
from cosmos.io import need, read_json, sha256_file, sha256_text, stamp
from cosmos.mdblocks import load_md
from cosmos.paths import F_PHENOMENON, F_SCENE, PROMPTS_ROOT, Workspace
from cosmos.prompts import load_prompt

QD = PROMPTS_ROOT / "construction" / "d_questions"
DISTRACTORS_PROMPT = QD / "distractors-and-context.md"
OPTIONS_PROMPT = QD / "option-wording.md"
CHECK_VOCAB = QD / "check-vocab.md"
FROZEN_FILES = (CHECK_VOCAB, vocab.EVALUATION_PROMPTS / "prompt06-anomaly.md", vocab.EVALUATION_PROMPTS / "prompt07-law.md",
                vocab.EVALUATION_PROMPTS / "prompt08-form.md")
F_DISTRACTORS, F_OPTIONS, F_CHANGES = "05-distractors-and-context.json", "06-option-writing.json", "card-changes.jsonl"
STEP_DISTRACTORS, STEP_OPTIONS = "distractors-context", "option-writing"
QUESTIONS = ("anomaly", "law", "form")                       # anomaly, law, form
ABSTAIN = {"anomaly": "cannot-determine", "law": "nota", "form": "nota"}   # each question's abstain option: always last, never gold
LETTERS = "ABCDEFG"
# On a binary x a step or a saturating form reads the same as the monotonic form of its direction.
ON_TWO_VALUES = {"step-up": "monotonic-increasing", "saturating-increase": "monotonic-increasing",
                 "step-down": "monotonic-decreasing", "saturating-decrease": "monotonic-decreasing"}
# An edited image is a PNG of up to about 8 MB, more than the Claude API takes for one image: every
# accepted image is sent as a JPEG copy of the same size.
JPEG_QUALITY = 95
DELIVERY = ("one user message per item, the image first and then the text of its question type; no system prompt; "
            "every item in a fresh conversation")
LENGTH_RATIO = 1.5                                   # the longest option text over the shortest, in words

DROPPED, WAIVED = "form option dropped by the author", "check waived by the author"
REVISED = "context revised by the author"
WAIVABLE = {"form-length": "the statements' word counts"}      # check id -> the start of its error


# ---------------------------------------------------------------- places and inputs


def runs_dir(ws: Path) -> Path:
    return Workspace(ws).question_runs


def run_dir(ws: Path, phen_id: str) -> Path:
    d = runs_dir(ws) / phen_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def image_runs_dir(ws: Path) -> Path:
    return Workspace(ws).image_runs


def card_file(ws: Path, phen_id: str) -> Path:
    return Workspace(ws).run(phen_id) / F_SCENE


def phenomenon_file(ws: Path, phen_id: str) -> Path:
    return run_dir(ws, phen_id) / F_PHENOMENON


def author(ws: Path, phen_id: str) -> dict:
    """The author's decisions on this phenomenon, from its events.jsonl: the candidates dropped from the
    form options, and the checks waived."""
    f = Workspace(ws).events(phen_id)
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.exists() else []
    return {"dropped": sorted({e["candidate_id"] for e in rows if e.get("event") == DROPPED}),
            "waived": sorted({e["check"] for e in rows if e.get("event") == WAIVED})}


def load_design(ws: Path, phen_id: str) -> dict:
    """The phenomenon's design record, as stored."""
    return need(card_file(ws, phen_id), "the scene card")


def load_card(ws: Path, phen_id: str) -> dict:
    """The design record as the questions use it: without the candidates the author dropped."""
    card = load_design(ws, phen_id)
    dropped = set(author(ws, phen_id)["dropped"])
    card["candidates"] = [c for c in card["candidates"] if c["id"] not in dropped]
    return card


def record_author(ws: Path, phen_id: str, event: dict) -> None:
    records.append_event(ws, phen_id, {"time": stamp(), **event})


def frozen() -> dict:
    """The frozen strings of the three questions and the check word lists, each read from its file by section."""
    def reader(name: str):
        path = vocab.EVALUATION_PROMPTS / name
        _, sections = load_md(path)
        return lambda section: mdblocks.fenced(sections, section, path)
    anomaly, law, form = reader("prompt06-anomaly.md"), reader("prompt07-law.md"), reader("prompt08-form.md")
    table = lambda section: dict(line.split(": ", 1) for line in form(section).split("\n"))  # noqa: E731
    return {"context": anomaly("CONTEXT"), "anomaly_stem": anomaly("STEM"), "definition": anomaly("DEFINITION"), "options": anomaly("OPTIONS"),
            "consistent": anomaly("CONSISTENT"), "inconsistent": anomaly("INCONSISTENT"), "cannot_determine": anomaly("CANNOT-DETERMINE"),
            "response_format": anomaly("RESPONSE-FORMAT"),
            "law_stem": law("STEM"), "law_option": law("OPTION-TEMPLATE"), "no_law": law("NO-LAW"), "law_nota": law("NOTA"),
            "instruction": form("INSTRUCTION"), "form_stem_relation": form("STEM relation-modification"), "form_terms": form("TERMS ordered-x"),
            "cases": form("CASES binary-x"), "form_stem_variable": form("STEM variable-modification"), "ordered": table("STATEMENT relation, ordered x"),
            "binary": table("STATEMENT relation, binary x"), "variable": form("STATEMENT variable-modification"), "nota": form("NOTA"),
            "marker": vocab.marker_words(), "context_banned": vocab.banned_context_words(),
            "stop": set(vocab.vocab_list(CHECK_VOCAB, "STOPWORDS"))}


def versions() -> dict:
    """The version and content hash of every file the text of the questions comes from."""
    out = {}
    for path in (*FROZEN_FILES, DISTRACTORS_PROMPT, OPTIONS_PROMPT):
        meta, _ = load_md(path)
        out[path.name] = {"version": str(meta.get("version", "")) if path in FROZEN_FILES else load_prompt(path).version,
                          "sha256": sha256_file(path)}
    return out


def image_on_disk(path: Path, sha: str) -> bool:
    """Whether the image file is there and is the image of this hash."""
    return path.exists() and sha256_file(path) == sha


def review(ws: Path, phen_id: str, card: dict) -> dict:
    """What the image review accepted, checked against the design record the images were drawn from and the
    images on disk: the record, its hash, the live candidates (id -> image, in design order), whether the
    phenomenon is established (and if not, why), and every problem found."""
    d = image_runs_dir(ws) / phen_id
    f = d / "03-review.json"
    if not f.exists():
        return {"record": None, "sha256": "", "live": {}, "established": False, "cause": "no review record", "problems": []}
    rec = read_json(f)
    problems = []
    edits = read_json(d / "01-editing-instructions.json")
    if edits["card_sha256"] != sha256_file(card_file(ws, phen_id)):
        problems.append("the images were drawn from another version of the scene card")
    drawn = {i["sha256"] for v in read_json(d / "02-editing.json")["variants"] for i in v["images"]}
    cands = {c["id"]: c for c in card["candidates"]}
    accepted = {}
    for v in rec["variants"]:
        c = cands.get(v["candidate_id"])
        if c is None or c["is_real"] != v["is_real"]:
            problems.append(f"the review's variant {v['candidate_id']} is not that candidate of the card")
            continue
        if v["state"] != "live":
            continue
        img = v["image"]
        if img["sha256"] not in drawn or not image_on_disk(d / img["file"], img["sha256"]):
            problems.append(f"{v['candidate_id']}: the accepted image {img['file']} is not the image drawn and reviewed")
        accepted[v["candidate_id"]] = {"file": img["file"], "sha256": img["sha256"], "served": img.get("served", "")}
    live = {c["id"]: accepted[c["id"]] for c in card["candidates"] if c["id"] in accepted}
    real = any(cands[c]["is_real"] for c in live)
    cause = "" if real and len(live) > 1 else ("the review accepted no real image" if not real else
                                                "the review accepted no counterfactual image")
    return {"record": rec, "sha256": sha256_file(f), "live": live, "established": not cause, "cause": cause, "problems": problems}


def change_log(d: Path) -> list[dict]:
    f = d / F_CHANGES
    return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()] if f.exists() else []


# ---------------------------------------------------------------- the text


def seed(phenomenon_name_id: str) -> str:
    """The phenomenon's seed: every option order of the phenomenon is drawn from it."""
    return sha256_text(phenomenon_name_id)


# The key each question enters the order hash under. The released packages were ordered with these keys, so they
# are fixed: another key would reorder the options and change the correct letters.
ORDER_KEYS = {"anomaly": "rp", "law": "ll", "form": "li"}


def order(phenomenon_name_id: str, question: str, keys: list[str]) -> list[str]:
    """The substantive options of one question in the phenomenon's order: sorted by a hash of the seed, the
    question's order key and the option, so the order depends on nothing else and is the same on every item."""
    s = seed(phenomenon_name_id)
    q = ORDER_KEYS[question]
    return sorted(keys, key=lambda k: sha256_text(f"{s}:{q}:{k}"))


def null_value(card: dict, c: dict) -> str:
    """The switch-off form's null value: the menu entry's null phrase cut before its first comma, colon or
    semicolon (what follows commonly describes the picture)."""
    m = next(m for m in card["phenomenon"]["menu"] if m["id"] == c["menu_id"])
    return re.split(r"[,:;]", m.get("null") or "", maxsplit=1)[0].strip()


def form_render(card: dict, fz: dict) -> tuple[str, dict[str, str], list[str]]:
    """The form question (the stem; for an ordered x the sentence saying what "it" and "the variable"
    stand for, for a binary x its two case lines) and one statement per candidate (id -> statement), from
    the frozen templates; and what keeps a statement from being rendered."""
    law, fill = card["phenomenon"]["law"], mdblocks.fill
    menu = {m["id"]: m for m in card["phenomenon"]["menu"]}
    x_type, statements, errs = law["x"]["type"], {}, []
    if card["modification"]["class"] == "variable":
        question = fill(fz["form_stem_variable"], {"Y": law["y"]["phrase"]}, where="form stem")
        for c in card["candidates"]:
            phrase = law["x"]["phrase"] if c["is_real"] else menu[c["menu_id"]].get("x_star", "")
            if not phrase.strip():
                errs.append(f"{c['id']}: no variable phrase to fill the statement")
                continue
            # An option begins a sentence, so the phrase takes a capital, as the template statements do.
            statements[c["id"]] = fill(fz["variable"], {"VARIABLE": phrase[:1].upper() + phrase[1:]}, where=f"form statement {c['id']}")
        return question, statements, errs
    question = fill(fz["form_stem_relation"], {"Y": law["y"]["phrase"], "X": law["x"]["phrase"]}, where="form stem")
    if x_type == "binary":
        values = law["x"].get("values") or []
        if len(values) != 2:
            return question, {}, [f"a binary x needs its two values on the card; got {values}"]
        question += "\n" + fill(fz["cases"], {"X_ONE": values[0], "X_TWO": values[1]}, where="form cases")
    else:
        question += " " + fill(fz["form_terms"], {"Y": law["y"]["phrase"], "X": law["x"]["phrase"]}, where="form terms")
    table = fz["binary"] if x_type == "binary" else fz["ordered"]
    for c in card["candidates"]:
        form = c["form"] if c["form"] != "constant" else "constant-null" if c["subtype"] == "switch-off" else "constant-level"
        form = ON_TWO_VALUES.get(form, form) if x_type == "binary" else form
        if form not in table:
            errs.append(f"{c['id']}: the form {form} has no statement for a {x_type} x")
            continue
        null = null_value(card, c) if form == "constant-null" else ""
        if form == "constant-null" and not null:
            errs.append(f"{c['id']}: the switch-off entry of the menu gives no null value")
            continue
        statements[c["id"]] = fill(table[form], {"NULL": null}, where=f"form statement {c['id']}")
    return question, statements, errs


def law_option(fz: dict, y: str, x: str) -> str:
    return mdblocks.fill(fz["law_option"], {"Y": y, "X": x}, where="law option")


def context_block(fz: dict, ctx: list[dict]) -> str:
    return mdblocks.fill(fz["context"], {"CONTEXT_ENTRIES": "\n".join(f"- {k['text']}" for k in ctx)}, where="context")


def phenomenon(card: dict, ctx: list[dict], phrases: list[dict], fz: dict) -> dict:
    """The phenomenon's text, rendered once: the context block and the three questions, with every option in
    the phenomenon's order and each abstain option last. `phrases` are the distractor phrases of the option step."""
    law, fid = card["phenomenon"]["law"], card["phenomenon_name_id"]
    question, statements, _ = form_render(card, fz)
    options = {"anomaly": {"consistent": fz["consistent"], "inconsistent": fz["inconsistent"]},
               "law": {"tested": law_option(fz, law["y"]["phrase"], law["x"]["phrase"]),
                      **{p["id"]: law_option(fz, p["y_phrase"].strip(), p["x_phrase"].strip()) for p in phrases},
                      "no-law": fz["no_law"]},
               "form": statements}
    abstain = {"anomaly": fz["cannot_determine"], "law": fz["law_nota"], "form": fz["nota"]}
    orders = {q: order(fid, q, list(options[q])) for q in QUESTIONS}
    letters = {q: {k: LETTERS[i] for i, k in enumerate(orders[q] + [ABSTAIN[q]])} for q in QUESTIONS}

    def block(q: str) -> str:
        lines = [f"{letters[q][k]}. {options[q][k]}" for k in orders[q]] + [f"{letters[q][ABSTAIN[q]]}. {abstain[q]}"]
        return mdblocks.fill(fz["options"], {"OPTION_LINES": "\n".join(lines)}, where=f"{q} options")

    ctx_block = context_block(fz, ctx)
    questions = {"anomaly": f"{fz['anomaly_stem']} {fz['definition']}", "law": f"{fz['law_stem']} {fz['definition']}", "form": question}
    text = {q: "\n\n".join([fz["instruction"], ctx_block, questions[q], block(q), fz["response_format"]]) for q in QUESTIONS}
    return {"seed": seed(fid), "order": orders, "letters": letters, "options": options, "context": ctx_block, "text": text}


def gold_table(card: dict, letters: dict) -> dict:
    """Every candidate's gold letter in each question, dead candidates included: anomaly real -> consistent,
    counterfactual -> inconsistent; law real -> no law needs to differ, counterfactual -> the law under
    test; form -> the candidate's own statement."""
    return {c["id"]: {"anomaly": letters["anomaly"]["consistent" if c["is_real"] else "inconsistent"],
                      "law": letters["law"]["no-law" if c["is_real"] else "tested"],
                      "form": letters["form"][c["id"]]} for c in card["candidates"]}


# ---------------------------------------------------------------- words the checks count


def same(a: str, b: str) -> bool:
    return canonical(a or "").lower() == canonical(b or "").lower()


def word_count(text: str) -> int:
    return len(re.findall(r"[\w'-]+", text or ""))


def content(text: str, stop: set[str]) -> set[str]:
    """The stems of a text's content words: words of two letters or more, stop words left out."""
    return {stem(w) for w in re.findall(r"[a-z][a-z'-]+", (text or "").lower()) if w not in stop}


def fact_text(card: dict) -> str:
    """The facts read from the real image: every question and every answer that is not a list of cells."""
    return " ".join(f"{f['question']} {'' if f['kind'] == 'locate' else f['answer']}" for f in card["original_image"]["reading"]["facts"])


def scene_words(card: dict, ctx: list[dict], stop: set[str]) -> set[str]:
    """Content words of the target-observation phrase, the reviewed context and the image's facts."""
    return content(" ".join([card["phenomenon"]["law"]["target_observation"], *(k["text"] for k in ctx), fact_text(card)]), stop)


def normal(text: str) -> str:
    """Lower case, punctuation and articles removed: how a distractor is compared with names it may not take."""
    return " ".join(w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in ("a", "an", "the"))


def name_forms(name: str) -> list[str]:
    """A law's name as the card writes it, and the same cut before its first parenthesis."""
    return [n for n in dict.fromkeys([(name or "").strip(), (name or "").split(" (")[0].strip()]) if n]


def contains(haystack: str, needle: str) -> bool:
    return bool(needle) and f" {normal(needle)} " in f" {normal(haystack)} "
