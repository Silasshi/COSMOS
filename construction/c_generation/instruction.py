"""Step c, editing instructions: the instruction of every gold version of a phenomenon, written from
its scene card.

One writer call per phenomenon (prompts/construction/c_generation/prompt04-editing-instruction.md)
-> 01-editing-instructions.json. The string sent for a counterfactual version is the frozen template with the
writer's Target sentences and the shared Preserve sentence filled in; the real version's string is
the frozen opener and reproduce sentence. `reassemble` builds the strings again from the stored reply
when only the frozen pieces changed; a version whose string changes has its images moved into
attempts/ and is drawn again.

Everything is written under <workspace>/image-construction/runs/<phen_id>/; the scene card is read
from <workspace>/scene-design/runs/<phen_id>/scene-card.json. Nothing is overwritten: a step done
again moves the old result into attempts/<n>/ first.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from cosmos import ask, schema, usage
from cosmos.canonical import canonical
from cosmos.io import need, read_json, set_aside, sha256_file, stamp, write_json
from cosmos.mdblocks import fenced, load_md
from cosmos.paths import F_SCENE, PROMPTS_ROOT, Workspace
from cosmos.prompts import load_prompt
from cosmos.vocab import comparative_terms, marker_words, vocab_list

from construction.b_deduction.change_lists import paired_ids
from construction.b_deduction.common import UNCLEAR, has_word

PROMPT_FILE = PROMPTS_ROOT / "construction" / "c_generation" / "prompt04-editing-instruction.md"
STEP = "editing-instruction"
PER_VARIANT = {True: 1, False: 1}          # is_real -> images per version: each version is drawn once

S, A = schema.S, schema.arr
schema.register(STEP, {
    "type": "object", "additionalProperties": False, "required": ["versions", "preserve"],
    "properties": {
        "versions": A({"type": "object", "additionalProperties": False, "required": ["id", "sentences", "review_line"],
                       "properties": {"id": S, "review_line": S,
                                      "sentences": A({"type": "object", "additionalProperties": False,
                                                      "required": ["fact", "text"], "properties": {"fact": S, "text": S}})}}),
        "preserve": S,
    },
})


# ---------------------------------------------------------------- places


def runs_dir(ws: Path) -> Path:
    return Workspace(ws).image_runs


def run_dir(ws: Path, phen_id: str) -> Path:
    d = runs_dir(ws) / phen_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def scene_dir(ws: Path, phen_id: str) -> Path:
    return Workspace(ws).run(phen_id)


def load_card(ws: Path, phen_id: str) -> dict:
    return need(scene_dir(ws, phen_id) / F_SCENE, "the scene card")


# ---------------------------------------------------------------- the card


def golds(card: dict) -> list[dict]:
    """The versions to draw: the real one first, then each counterfactual gold, in card order."""
    out = [c for c in card["candidates"] if c["role"] == "gold" and c.get("status", "candidate") == "candidate"]
    return sorted(out, key=lambda c: not c["is_real"])


def facts_of(card: dict) -> dict[str, dict]:
    return {f["id"]: f for f in card["original_image"]["reading"]["facts"]}


CELL = re.compile(r"\b([A-Z])([1-9][0-9]?)\b")


def cells_in(value) -> set[str]:
    if isinstance(value, list):
        return {str(v).strip() for v in value}
    return {a + b for a, b in CELL.findall(str(value))}


def changed(fact: dict, change: dict) -> bool:
    if fact["kind"] == "locate":
        return cells_in(change.get("to")) != cells_in(fact.get("answer"))
    return canonical(str(change.get("to", ""))).lower() != canonical(str(fact.get("answer", ""))).lower()


def drawn(fact: dict, change: dict) -> bool:
    """Whether a counterfactual's change reaches its editing instruction: its answer differs from the
    original image's, or its change list writes a look of its own for the fact. The answer can stay
    while the look moves (a tail back on the body leaves "which appendages are detached" with the same
    answer), and that look must be drawn too."""
    return changed(fact, change) or bool(str(change.get("appearance", "")).strip())


def frame(card: dict) -> list[str]:
    """The facts at least one counterfactual version draws its own way (drawn()): whole-picture and
    location facts, in the order the readers asked them. A cell-by-cell fact is a location hint,
    not a fact of the frame, unless a version changes nothing else (then its question is)."""
    facts, order = facts_of(card), [f["id"] for f in card["original_image"]["reading"]["facts"]]
    ids: set[str] = set()
    for c in golds(card):
        if c["is_real"]:
            continue
        own = {ch["fact"] for ch in c["changes"] if ch["fact"] in facts and facts[ch["fact"]]["kind"] in ("whole", "locate")
               and drawn(facts[ch["fact"]], ch)}
        if not own:     # only cell-by-cell changes: their question becomes the fact of the frame
            own = {facts[ch["fact"]]["q"] for ch in c["changes"] if ch["fact"] in facts and drawn(facts[ch["fact"]], ch)}
        ids |= own
    return [i for i in dict.fromkeys([o if "@" not in o else o.split("@")[0] for o in order]) if i in ids]


def value_of(card: dict, cand: dict, fid: str) -> dict:
    """What one version says about one fact of the frame."""
    facts = facts_of(card)
    if fid in facts:
        ch = next((c for c in cand["changes"] if c["fact"] == fid), None)
        if ch and not cand["is_real"] and drawn(facts[fid], ch):
            return {"answer": ch["to"], "appearance": ch.get("appearance", ""), "like": ch.get("like", "")}
        return {"answer": facts[fid]["answer"], "appearance": "", "like": ""}
    cells = [f for f in facts.values() if f.get("q") == fid and f["kind"] == "per-cell"]     # a question read cell by cell
    out = []
    for f in cells:
        ch = next((c for c in cand["changes"] if c["fact"] == f["id"]), None)
        if ch and not cand["is_real"] and drawn(f, ch):
            out.append(f"{f['cell']}: {ch['to']} ({ch.get('appearance', '')})")
        else:
            out.append(f"{f['cell']}: {f['answer']}")
    return {"answer": "; ".join(out), "appearance": "", "like": ""}


def kept_facts(card: dict, fr: list[str]) -> list[str]:
    """The facts the Preserve sentence is written from: scene invariants, x cues and paired
    manifestations (declared, or of a question that serves paired) no version changes. A fact whose
    answer says something is absent ("no grey dust", "above none") is left out: it can only be kept
    by a negation, which the instruction may not hold, and turned positive ("clean, dust-free") it
    collides with what the versions draw."""
    ed = card["editing"]
    facts = facts_of(card)
    absent = frozen()["negation"]
    paired = sorted(paired_ids(ed, {"facts": list(facts.values())}))
    ids = [i for i in dict.fromkeys(ed.get("scene_invariants", []) + ed.get("x_cues", []) + paired)
           if i not in fr and i in facts and str(facts[i].get("answer", "")).lower() != UNCLEAR
           and not has_word(" ".join(facts[i]["answer"]) if isinstance(facts[i]["answer"], list) else str(facts[i]["answer"]), absent)]
    return ids


def law_names(card: dict) -> list[str]:
    law = card["phenomenon"]["law"]
    names = [law.get("law_name", "")] + [c.get("law", "") for c in law.get("chain", [])]
    return [n.split(" (")[0].strip() for n in names if n and n.split(" (")[0].strip()]


# ---------------------------------------------------------------- the frozen pieces


def frozen() -> dict:
    """The frozen pieces of the prompt file: the opener, the counterfactual template, the real
    version's template (the opener and the reproduce sentence) and the check lists."""
    _, sections = load_md(PROMPT_FILE)
    return {"opener": fenced(sections, "Opener", PROMPT_FILE).strip(), "template": fenced(sections, "Edit Template", PROMPT_FILE),
            "reproduce": fenced(sections, "Reproduce", PROMPT_FILE),
            "negation": vocab_list(PROMPT_FILE, "NEGATION-WORDS"),
            "status": vocab_list(PROMPT_FILE, "EDIT-STATUS-WORDS")}


def assemble(fz: dict, sentences: list[str], preserve: str) -> str:
    """The string sent for a counterfactual version: the edit template, its three slots filled once."""
    slots = {"opener": fz["opener"], "target": " ".join(s.strip() for s in sentences), "preserve": preserve.strip()}
    return re.sub(r"\{\{(opener|target|preserve)\}\}", lambda m: slots[m.group(1)], fz["template"])


def assemble_real(fz: dict) -> str:
    """The string sent for the real version: the opener and the frozen reproduce sentence, no Target."""
    return fz["reproduce"].replace("{{opener}}", fz["opener"])


def sent_for(fz: dict, variant: dict, payload: dict) -> str:
    """What a gold version's string must be, assembled from the frozen pieces and the writer's reply (a
    version redrawn with parts of the shared Preserve left out carries its own)."""
    if variant["is_real"]:
        return assemble_real(fz)
    v = next(x for x in payload["versions"] if x["id"] == variant["candidate_id"])
    return assemble(fz, [s["text"] for s in v["sentences"]], v.get("preserve") or payload["preserve"])


def banned_in(text: str, words: list[str]) -> list[str]:
    text = text.replace("’", "'")
    hits = has_word(text, words)
    hits += [t for t in re.findall(r"[A-Za-z]+n't\b", text)]
    hits += ["".join(m) for m in CELL.findall(text)]
    hits += re.findall(r"\b(?:rows?|columns?)\s+[0-9A-H]\b", text, re.IGNORECASE)
    return hits


# ---------------------------------------------------------------- the writer


def writer_slots(card: dict, fr: list[str]) -> dict:
    facts = facts_of(card)

    def fact_line(fid: str) -> str:
        if fid in facts:
            f = facts[fid]
            kind = "location" if f["kind"] == "locate" else "whole picture"
            return f"{fid} ({kind}): {f['question']}"
        f = next(x for x in facts.values() if x.get("q") == fid)
        return f"{fid} (read cell by cell): {f['question']}"

    versions = []
    for c in golds(card):
        head = f"{c['id']} ({'the photograph as the readers read it' if c['is_real'] else 'a version'}):"
        rows = []
        for fid in fr:
            v = value_of(card, c, fid)
            ans = ", ".join(v["answer"]) if isinstance(v["answer"], list) else v["answer"]
            row = f"  {fid}: {ans}"
            if v["appearance"]:
                row += f"\n      how it looks: {v['appearance']}"
            if v["like"]:
                row += f"\n      draw it like {v['like']}"
            rows.append(row)
        versions.append(head + "\n" + "\n".join(rows))
    hints = []
    for c in golds(card):
        for ch in c["changes"]:
            f = facts.get(ch["fact"])
            if f and f["kind"] == "per-cell" and drawn(f, ch) and ch.get("appearance"):
                hints.append(f"{c['id']}, {ch['fact']} ({f['question']}): {ch['to']}. {ch['appearance']}")
    likes = []
    for lid in dict.fromkeys(ch.get("like", "") for c in golds(card) for ch in c["changes"] if ch.get("like")):
        f = facts.get(lid)
        if f:
            ans = ", ".join(f["answer"]) if isinstance(f["answer"], list) else f["answer"]
            likes.append(f"{lid}: {f['question']} -> {ans}")
    kept = []
    for kid in kept_facts(card, fr):
        f = facts[kid]
        ans = ", ".join(f["answer"]) if isinstance(f["answer"], list) else f["answer"]
        kept.append(f"{kid}: {f['question']} -> {ans}")
    return {"grid": card["original_image"]["reading"]["grid"]["text"],
            "subject": card["phenomenon"]["law"].get("target_observation", ""),
            "frame": "\n".join(fact_line(f) for f in fr),
            "versions": "\n\n".join(versions),
            "hints": "\n".join(hints) or "(none)",
            "likes": "\n".join(likes) or "(none)",
            "kept": "\n".join(kept) or "(none)"}


def check_words(card: dict) -> list[str]:
    """The words no sentence of the instruction may hold: negations, status words, comparatives, the
    scene's marker words and the names of the laws."""
    fz = frozen()
    return fz["negation"] + fz["status"] + comparative_terms() + marker_words() + law_names(card)


def writer_check(card: dict, fr: list[str], words: list[str]):
    want = [c["id"] for c in golds(card)]

    def check(p: dict) -> list[str]:
        errs = []
        vs = p.get("versions") or []
        got = [v.get("id") for v in vs]
        if sorted(got) != sorted(want) or len(got) != len(set(got)):
            errs.append(f"versions must be exactly {want}, each once; got {got}")
        for v in vs:
            fids = [s.get("fact") for s in v.get("sentences") or []]
            if fids != fr:
                errs.append(f"{v.get('id')}: one sentence per fact, exactly {fr} in this order; got {fids}")
            for s in v.get("sentences") or []:
                t = (s.get("text") or "").strip()
                if not t:
                    errs.append(f"{v.get('id')}/{s.get('fact')}: empty sentence")
                hits = banned_in(t, words)
                if hits:
                    errs.append(f"{v.get('id')}/{s.get('fact')}: banned words or cell names {sorted(set(hits))}: {t}")
            if not (v.get("review_line") or "").strip():
                errs.append(f"{v.get('id')}: empty review_line")
        pres = (p.get("preserve") or "").strip()
        if not pres:
            errs.append("empty preserve")
        hits = banned_in(pres, words)
        if hits:
            errs.append(f"preserve: banned words or cell names {sorted(set(hits))}: {pres}")
        return errs
    return check


def render(ws: Path, phen_id: str) -> str:
    """The text the writer is sent for a phenomenon (its user message), without a call."""
    card = load_card(ws, phen_id)
    return load_prompt(PROMPT_FILE).fill(**writer_slots(card, frame(card)))


def cmd_instruction(ws: Path, phen_id: str, redo: bool = False, reassemble: bool = False) -> dict:
    """The editing instructions of a phenomenon. redo asks the writer again; reassemble builds every
    string again from the writer's stored reply under the current frozen pieces, without a call (for
    a change to the frozen pieces only: the stored reply must pass the current check, on the same
    card). A version whose string changes is drawn again: its images move into attempts/ with the old
    instructions."""
    d = run_dir(ws, phen_id)
    out = d / "01-editing-instructions.json"
    old = read_json(out) if out.exists() else None
    if old and not (redo or reassemble):
        return old
    card = load_card(ws, phen_id)
    card_sha = sha256_file(scene_dir(ws, phen_id) / F_SCENE)
    fr = frame(card)
    if not fr:
        raise SystemExit(f"{phen_id}: no counterfactual version changes any fact; nothing to draw")
    fz = frozen()
    check = writer_check(card, fr, check_words(card))
    prompt = load_prompt(PROMPT_FILE)
    if reassemble and not redo:
        if not old or old.get("check_errors"):
            raise SystemExit(f"{phen_id}: no checked writer reply to assemble again; write the instructions instead")
        if old["card_sha256"] != card_sha or old["frame"] != fr:
            raise SystemExit(f"{phen_id}: the card changed since the instructions were written; write them again")
        errors = check(old["payload"])
        if errors:
            raise SystemExit(f"{phen_id}: the stored reply fails the current check ({'; '.join(errors)[:300]}); write the instructions again")
        payload, written, writer = old["payload"], old["written"], old["writer"]
    else:
        payload, errors = ask.ask(d, STEP, PROMPT_FILE, writer_slots(card, fr), [], check)
        written = stamp()
        writer = {"model": ask.STEP_MODEL.get(STEP, usage.DEFAULT_MODEL), "effort": ask.STEP_EFFORT.get(STEP, ask.DEFAULT_EFFORT)}
    rec = {"phen_id": phen_id, "card_sha256": card_sha,
           "prompt_file": PROMPT_FILE.relative_to(PROMPTS_ROOT.parent).as_posix(), "prompt_version": prompt.version,
           "prompt_file_sha256": sha256_file(PROMPT_FILE), "writer": writer,
           "frame": fr, "check_errors": errors, "written": written, "payload": payload, "variants": []}
    if reassemble and not redo:
        rec["reassembled"] = {"at": stamp(), "from_prompt_version": old["prompt_version"],
                              "from_prompt_file_sha256": old["prompt_file_sha256"]}
    if not errors:
        by_id = {v["id"]: v for v in payload["versions"]}
        for c in golds(card):
            v = {"candidate_id": c["id"], "is_real": c["is_real"], "subtype": c["subtype"], "images": PER_VARIANT[c["is_real"]],
                 "review_line": by_id[c["id"]]["review_line"].strip()}
            v["sent"] = sent_for(fz, v, payload)
            v["sent_sha256"] = hashlib.sha256(v["sent"].encode("utf-8")).hexdigest()
            rec["variants"].append(v)
        rec["preserve"] = payload["preserve"].strip()
    before = {v["candidate_id"]: v["sent"] for v in (old or {}).get("variants", [])}
    again = [v["candidate_id"] for v in rec["variants"] if (d / "02-editing" / v["candidate_id"]).exists()
             and before.get(v["candidate_id"]) != v["sent"]]
    set_aside(d, ["01-editing-instructions.json"] + [f"02-editing/{c}" for c in again])
    write_json(out, rec)
    print(f"{phen_id}: {'instructions for ' + str(len(rec['variants'])) + ' versions' if not errors else 'MECHANICAL FAILURE: ' + '; '.join(errors)[:400]}"
          + (" (assembled again from the stored reply)" if reassemble and not redo else "")
          + (f"; drawn again: {', '.join(again)} (the earlier images are in attempts/)" if again else ""), flush=True)
    return rec


def string_errors(prompts: dict) -> list[str]:
    """Every recorded string must be the assembly of the current frozen pieces and the writer's reply."""
    fz = frozen()
    return [f"{v['candidate_id']}: the string recorded is not the assembly of the frozen pieces"
            for v in prompts["variants"] if v["sent"] != sent_for(fz, v, prompts["payload"])
            or v["sent_sha256"] != hashlib.sha256(v["sent"].encode("utf-8")).hexdigest()]
