"""What the models are asked: the check of a release list, the frozen strings every text is built from, and the
units (one call each) of a setting.

check   no model: the list's rows hash to the value its header records; each phenomenon package hashes to its row's
        value (the package in place, or the earlier one kept under attempts/ when the questions were built again
        since); each of its three texts hashes to the value the package records and is built of the frozen strings
        in the frozen order (the instruction first, the context block, the frozen stem with what follows it, the
        options with the frozen fixed options at their letters and the abstain option last, the response format at
        the end); each accepted image hashes to its recorded value (the image in place, or the earlier one kept
        under attempts/ when it was redrawn since).
"""

from __future__ import annotations

import re
from pathlib import Path

from cosmos import config, mdblocks
from cosmos.hashing import sha256_bytes
from cosmos.io import kept, read_json, sha256_text, stamp, write_json
from cosmos.paths import PROMPTS_ROOT, Workspace
from cosmos.release import load_manifest, package_file, package_of, real_candidate  # noqa: F401  (re-exported)
from cosmos.scoring import ABSTAIN, NO_LAW, QUESTIONS, TESTED  # noqa: F401  (re-exported)

PROMPTS = PROMPTS_ROOT / "evaluation"
ANOMALY_FILE, LAW_FILE, FORM_FILE = PROMPTS / "prompt06-anomaly.md", PROMPTS / "prompt07-law.md", PROMPTS / "prompt08-form.md"
ANSWER_KEY_FILE, MULTI_TURN_FILE = PROMPTS / "answer-key.md", PROMPTS / "multi-turn.md"
LETTERS = "ABCDEFG"
DELIVERY = ("one user message per item, the image first and then the text of its question type; no system prompt; "
            "every item in a fresh conversation")


# ---------------------------------------------------------------- the frozen strings


def frozen_strings(path: Path) -> dict[str, str]:
    """A prompt file's frozen strings, the parts the texts are built from: the fenced block of each section that
    has one, by section. The rest of the file is never delivered."""
    _, sections = mdblocks.load_md(path)
    return {s: mdblocks.fenced(sections, s, path) for s, body in sections.items() if "```" in body}


def frozen() -> dict[str, str]:
    """The frozen strings of the three questions, by the names the text checks use."""
    anomaly, law, form = frozen_strings(ANOMALY_FILE), frozen_strings(LAW_FILE), frozen_strings(FORM_FILE)
    return {"context": anomaly["CONTEXT"], "anomaly_stem": anomaly["STEM"], "definition": anomaly["DEFINITION"], "options": anomaly["OPTIONS"],
            "consistent": anomaly["CONSISTENT"], "inconsistent": anomaly["INCONSISTENT"], "cannot_determine": anomaly["CANNOT-DETERMINE"],
            "response_format": anomaly["RESPONSE-FORMAT"], "law_stem": law["STEM"], "law_option": law["OPTION-TEMPLATE"],
            "no_law": law["NO-LAW"], "law_nota": law["NOTA"], "instruction": form["INSTRUCTION"],
            "form_stem_relation": form["STEM relation-modification"], "form_terms": form["TERMS ordered-x"], "cases": form["CASES binary-x"],
            "form_stem_variable": form["STEM variable-modification"], "nota": form["NOTA"]}


def slot_pattern(template: str) -> re.Pattern:
    """A frozen template as a pattern: its text verbatim, each [SLOT] any non-empty run on one line."""
    parts = mdblocks.SLOT_RE.split(template)
    return re.compile("".join(re.escape(p) + ("[^\n]+" if i < len(parts) - 1 else "") for i, p in enumerate(parts)))


def text_problems(pkg: dict, fz: dict) -> list[str]:
    """How the three delivered texts depart from the frozen strings and the frozen order. The Anomaly text is
    rendered whole from the frozen strings and the phenomenon's letters; the Law and Form texts are held to
    their frozen parts, with the card's phrases matched as slots. All three open with the instruction."""
    text, letters, order, errs = pkg["text"], pkg["letters"], pkg["order"], []
    ctx = text["context"]
    opening = fz["context"].split("[CONTEXT_ENTRIES]")[0]
    entries = ctx[len(opening):].split("\n") if ctx.startswith(opening) else []
    if not entries or any(not e.startswith("- ") or not e[2:].strip() for e in entries):
        errs.append("the context block is not the frozen opening followed by '- ' entries")

    def block(q: str, lines: list[str]) -> str:
        return mdblocks.fill(fz["options"], {"OPTION_LINES": "\n".join(lines)}, where=f"{q} options")

    anomaly_text = {"consistent": fz["consistent"], "inconsistent": fz["inconsistent"]}
    anomaly_lines = [f"{letters['anomaly'][k]}. {anomaly_text[k]}" for k in order["anomaly"]] + [f"{letters['anomaly'][ABSTAIN['anomaly']]}. {fz['cannot_determine']}"]
    anomaly_question = f"{fz['anomaly_stem']} {fz['definition']}"
    if text["anomaly"] != "\n\n".join([fz["instruction"], ctx, anomaly_question, block("anomaly", anomaly_lines), fz["response_format"]]):
        errs.append("anomaly: the text is not the frozen Anomaly text with the phenomenon's context and letters")

    for q, stem in (("law", f"{fz['law_stem']} {fz['definition']}"), ("form", None)):
        t = text[q]
        head = f"{fz['instruction']}\n\n{ctx}\n\n"
        if not t.startswith(head):
            errs.append(f"{q}: the text does not open with the frozen instruction and the phenomenon's context block")
            continue
        if not t.endswith("\n\n" + fz["response_format"]):
            errs.append(f"{q}: the text does not end with the frozen response format")
            continue
        body = t[len(head):-len("\n\n" + fz["response_format"])]
        question, sep, options = body.rpartition("\n\n")
        lines = options.split("\n")
        if not sep or lines[0] != fz["options"].split("\n", 1)[0]:
            errs.append(f"{q}: no options block before the response format")
            continue
        lines = lines[1:]
        n = len(order[q]) + 1
        if len(lines) != n or [ln.split(". ", 1)[0] for ln in lines] != list(LETTERS[:n]):
            errs.append(f"{q}: the options are not lettered A to {LETTERS[n - 1]} in order")
            continue
        if lines[-1] != f"{letters[q][ABSTAIN[q]]}. {fz['law_nota'] if q == 'law' else fz['nota']}":
            errs.append(f"{q}: the last option is not the frozen abstain option")
        if q == "law":
            if question != stem:
                errs.append("law: the stem is not the frozen Law stem")
            law = slot_pattern(fz["law_option"])
            for k, ln in zip(order["law"], lines):
                opt = ln.split(". ", 1)[1]
                if k == NO_LAW and opt != fz["no_law"]:
                    errs.append("law: the no-law option is not the frozen sentence")
                elif k != NO_LAW and not law.fullmatch(opt):
                    errs.append(f"law: the option {k} is not the frozen law template")
        else:
            # The relation stem: with its two case lines (a binary x), or followed by what "it" and "the variable"
            # stand for (an ordered x); the variable stem alone.
            first, _, cases = question.partition("\n")
            stems = (slot_pattern(fz["form_stem_relation"]),) if cases else (
                slot_pattern(f"{fz['form_stem_relation']} {fz['form_terms']}"), slot_pattern(fz["form_stem_variable"]))
            if not any(s.fullmatch(first) for s in stems):
                errs.append("form: the stem is not a frozen Form stem")
            if cases and not slot_pattern(fz["cases"]).fullmatch(cases):
                errs.append("form: the lines under the stem are not the frozen case lines")
            for k, ln in zip(order["form"], lines):
                if not ln.split(". ", 1)[1].strip():
                    errs.append(f"form: the option {k} is empty")
    return errs


# ---------------------------------------------------------------- places


def check_name(ws: Path, manifest: Path) -> Path:
    """checks/<list>.json, below the evaluation folder; a list in a folder of the release lists (a later
    version, v2/batch-1.json) keeps its folder, so its check never takes the place of the check of the earlier list
    of the same name."""
    try:
        rel = manifest.resolve().relative_to(Workspace(ws).release_dir.resolve())
    except ValueError:
        rel = Path(manifest.name)
    return Path("checks") / rel.with_suffix(".json")


def check_file(ws: Path, root: Path, manifest: Path) -> Path:
    return root / check_name(ws, manifest)


def image_of(ws: Path, image: dict) -> Path | None:
    """An accepted image as a package records it (its file below image-construction/runs/<phen_id>/, its hash):
    the file in place, or the earlier one kept under that folder's attempts/ (an image redrawn since); None
    when neither is."""
    w = Workspace(ws)
    rel = Path(image["file"]).relative_to(w.image_runs.relative_to(w.root))
    return kept(w.image_runs / rel.parts[0], Path(*rel.parts[1:]).as_posix(), image["sha256"])


def jpeg_copy(ws: Path, image: dict, root: Path) -> tuple[Path, dict]:
    """The image as sent: a JPEG copy of the accepted image at its own size (an edited image is a PNG of
    several MB, more than the Claude API takes), named by the accepted image's hash so that the name says
    nothing of its phenomenon, candidate or role."""
    from PIL import Image

    from cosmos.images import jpeg
    from cosmos.io import sha256_file

    out = root / "images" / f"{image['sha256'][:16]}.jpg"
    if not out.exists():
        src = image_of(ws, image)
        if src is None:
            raise SystemExit(f"{ws / image['file']}: neither it nor a copy under attempts/ is the image the package records")
        out.parent.mkdir(parents=True, exist_ok=True)
        jpeg(src, out)
    with Image.open(out) as im:
        size = list(im.size)
    return out, {"sent_file": out.name, "sent_sha256": sha256_file(out), "sent_size": size}


# ---------------------------------------------------------------- check


def check_phenomenon(ws: Path, row: dict, fz: dict) -> dict:
    """One list row against its package and images; problems is empty when the phenomenon can be run."""
    f = package_of(ws, row["phen_id"], row.get("package_sha256", ""))
    out = {"phen_id": row["phen_id"], "phenomenon_name_id": row.get("phenomenon_name_id", ""), "problems": []}
    if f is None:
        out["problems"].append(f"no package of the hash the list gives, at {package_file(ws, row['phen_id'])} or under its attempts/")
        return out
    raw = f.read_bytes()
    out["package_sha256"], out["package_file"] = sha256_bytes(raw), f.relative_to(ws).as_posix()
    pkg = read_json(f)
    if pkg.get("state") != "assembled" or not pkg.get("items"):
        out["problems"].append(f"the package is {pkg.get('state')}, with {len(pkg.get('items') or [])} items")
        return out
    if pkg["phenomenon_name_id"] != row.get("phenomenon_name_id"):
        out["problems"].append(f"the package's phenomenon is {pkg['phenomenon_name_id']}, the list's {row.get('phenomenon_name_id')}")
    for q in QUESTIONS:
        if sha256_text(pkg["text"][q]) != pkg["text"]["sha256"][q]:
            out["problems"].append(f"{q}: the text does not hash to the value the package records")
    out["problems"] += text_problems(pkg, fz)
    inverse = {q: {v: k for k, v in pkg["letters"][q].items()} for q in QUESTIONS}
    live = [c for c, g in pkg["gold"].items() if g.get("live")]
    for item in pkg["items"]:
        if image_of(ws, item["image"]) is None:
            out["problems"].append(f"{item['item_id']}: the image is missing or is not the image the package records")
        if inverse[item["question"]].get(item["gold"]) == ABSTAIN[item["question"]]:
            out["problems"].append(f"{item['item_id']}: the gold is the abstain option")
        if item["gold"] != pkg["gold"][item["candidate_id"]][item["question"]]:
            out["problems"].append(f"{item['item_id']}: the gold is not the package's gold table")
    reals = [c for c in live if pkg["gold"][c]["anomaly"] == pkg["letters"]["anomaly"]["consistent"]]
    if len(reals) != 1 or len(live) < 2:
        out["problems"].append(f"the phenomenon has {len(reals)} real and {len(live) - len(reals)} counterfactual images; it needs one and at least one")
    out["items"], out["images"] = len(pkg["items"]), len(live)
    return out


def cmd_check(ws: Path, root: Path, manifest_path: Path) -> dict:
    """The check of a release list -> <root>/checks/<list>.json."""
    man = load_manifest(manifest_path)
    fz = frozen()
    phenomena = [check_phenomenon(ws, row, fz) for row in man["rows"]]
    rec = {"manifest": {k: v for k, v in man.items() if k != "rows"}, "code_version": config.commit(), "checked": stamp(),
           "phenomena": phenomena, "passed": [f["phen_id"] for f in phenomena if not f["problems"]] if man["rows_ok"] else []}
    write_json(check_file(ws, root, manifest_path), rec)
    bad = [f for f in phenomena if f["problems"]]
    print(f"{manifest_path.name}: {len(phenomena)} phenomena, {len(rec['passed'])} pass"
          + ("" if man["rows_ok"] else "; the list's rows do not hash to its recorded value, nothing passes"), flush=True)
    for f in bad[:20]:
        print(f"  {f['phen_id']}: {'; '.join(f['problems'])[:400]}", flush=True)
    return rec


# ---------------------------------------------------------------- texts and units


def option_texts(pkg: dict, q: str) -> dict[str, str]:
    """Each option of a question as delivered (key -> sentence), read off the phenomenon's text by its letters."""
    lines = pkg["text"][q].split("\n\nOptions:\n", 1)[1].split("\n\n", 1)[0].split("\n")
    by_letter = dict(line.split(". ", 1) for line in lines)
    return {k: by_letter[letter] for k, letter in pkg["letters"][q].items()}


def without_context(pkg: dict, q: str) -> str:
    """A question's text with the context block left out; the other paragraphs stay byte for byte."""
    paras = pkg["text"][q].split("\n\n")
    if pkg["text"]["context"] not in paras:
        raise SystemExit(f"{pkg['phenomenon_name_id']} {q}: no context to leave out")
    return "\n\n".join(p for p in paras if p != pkg["text"]["context"])


def after_context(pkg: dict, text: str, blocks: list[str]) -> str:
    """A question's text with blocks set between the context block and the question, in the order given."""
    ctx = pkg["text"]["context"] + "\n\n"
    if text.count(ctx) != 1:
        raise SystemExit(f"{pkg['phenomenon_name_id']}: the context block is not where the blocks go")
    return text.replace(ctx, ctx + "".join(b + "\n\n" for b in blocks))


def unit_text(pkg: dict, q: str, no_context: bool = False) -> str:
    """The text one unit of question q is sent: the question's text as packaged, or without its context block."""
    return without_context(pkg, q) if no_context else pkg["text"][q]


def unit_id(pkg: dict, cid: str, phenomenon_level: str = "") -> str:
    """The id of one call: <phenomenon>-<candidate> for an image; for a call asked once per phenomenon, the phenomenon id with
    phenomenon_level (a suffix, empty for none) after it."""
    return f"{pkg['phenomenon_name_id']}-{cid}" if cid else pkg["phenomenon_name_id"] + (f"-{phenomenon_level}" if phenomenon_level else "")


def make_unit(pkg: dict, cid: str, question: str, text: str, image: dict | None, phenomenon_level: str = "") -> dict:
    """One call: what is sent (the text, the image or none) and which phenomenon, candidate and question it is for."""
    return {"unit_id": unit_id(pkg, cid, phenomenon_level), "phen_id": pkg["phen_id"], "phenomenon_name_id": pkg["phenomenon_name_id"],
            "question": question, "candidate_id": cid, "text": text, "text_sha256": sha256_text(text), "image": image}


def live_images(pkg: dict) -> dict[str, dict]:
    """The accepted image of each live candidate."""
    return {it["candidate_id"]: it["image"] for it in pkg["items"] if it["question"] == "anomaly" and pkg["gold"][it["candidate_id"]].get("live")}
