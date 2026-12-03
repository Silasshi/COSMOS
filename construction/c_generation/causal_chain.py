"""Step c, causal chains: one short line per version of a phenomenon, the law as it holds in the
version -> what in the original image the law acts on -> what the picture then shows. The image
review shows these lines to the person who checks the edited images, and the VLM as judge is told
the version's line. A line is written in English and in the reviewers' language (the key `rl`) from
the change lists' steps (04-change-lists.json), not by the editing instruction's writer, so a look the
instruction left out still shows up as a picture that does not match its line.

The lines are written once (one call) into 03-causal-chain.json, and again only when the card, the
reasoning or the prompt file changed or the last reply failed its check.
"""
from __future__ import annotations

import re
from pathlib import Path

from cosmos import ask, forms, schema
from cosmos.io import read_json, set_aside, sha256_file, stamp, write_json
from cosmos.paths import F_SCENE, PROMPTS_ROOT
from cosmos.prompts import load_prompt

from .instruction import golds, load_card, run_dir, scene_dir

CHAIN_FILE = PROMPTS_ROOT / "construction" / "c_generation" / "causal-chain.md"
CHAIN_STEP = "causal-chain"
F_CHANGE_LISTS = "04-change-lists.json"
MAX_EN_WORDS, MAX_RL_CHARS = 50, 90
CELL = re.compile(r"\b[A-Z][1-9][0-9]?\b|\b(?:[Rr]ows?|[Cc]olumns?)\s+[0-9A-H]\b")
LANGS = ("en", "rl")
schema.register(CHAIN_STEP, {
    "type": "object", "additionalProperties": False, "required": ["versions"],
    "properties": {"versions": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "en", "rl"],
        "properties": {"id": {"type": "string"}, "en": {"type": "string"}, "rl": {"type": "string"}}}}},
})


def steps(ws: Path, phen_id: str) -> dict[str, list[str]]:
    """Each counterfactual version's chain as the change lists' reasoning wrote it, from the fixed
    conditions through the changed law to the visible result. The reasoning on file must be the one
    the scene card was built from: the same changes for every counterfactual version drawn."""
    card = load_card(ws, phen_id)
    by_id = {c["id"]: c for c in read_json(scene_dir(ws, phen_id) / F_CHANGE_LISTS)["payload"]["counterfactuals"]}
    out = {}
    for c in golds(card):
        if c["is_real"]:
            continue
        r = by_id.get(c["id"])
        if not r or r["changes"] != c["changes"] or not r.get("steps"):
            raise SystemExit(f"{phen_id} {c['id']}: the reasoning on file is not the one its scene card was built from")
        out[c["id"]] = r["steps"]
    return out


def chain_check(payload: dict, ids: list[str]) -> list[str]:
    """Every version once; each line, in each language, three non-empty parts joined by arrows, the
    middle one the same in every version; no grid cell, row or column; short."""
    got = [v.get("id") for v in payload.get("versions") or []]
    if sorted(got) != sorted(ids) or len(got) != len(set(got)):
        return [f"versions must be exactly {ids}, each once; got {got}"]
    errs = []
    for lang in LANGS:
        middles = set()
        for v in payload["versions"]:
            line = (v.get(lang) or "").strip()
            parts = [p.strip() for p in line.split("→")]
            if len(parts) != 3 or not all(parts):
                errs.append(f"{v['id']} {lang}: not three non-empty parts joined by →: {line}")
                continue
            middles.add(parts[1])
            if CELL.search(line):
                errs.append(f"{v['id']} {lang}: names a grid cell, row or column: {line}")
            if lang == "en" and len(line.split()) > MAX_EN_WORDS:
                errs.append(f"{v['id']} en: {len(line.split())} words, at most {MAX_EN_WORDS}: {line}")
            chars = len(re.sub(r"\s", "", line))
            if lang == "rl" and chars > MAX_RL_CHARS:
                errs.append(f"{v['id']} rl: {chars} characters, at most {MAX_RL_CHARS}: {line}")
        if len(middles) > 1:
            errs.append(f"{lang}: the middle part must be the same in every version; got {sorted(middles)}")
    return errs


def chain_slots(card: dict, rec: dict, chain: dict[str, list[str]]) -> dict:
    """The writer's slots: the phenomenon, the law in the real world, the fixed conditions and, per
    version, its law sentence with the real version's reason or the counterfactual version's steps.
    rec is the phenomenon's explanation record (the forms' words)."""
    menu_of = {c["id"]: c["menu_id"] for c in card["candidates"]}
    blocks = []
    for c in golds(card):
        if c["is_real"]:
            blocks.append(f"{c['id']} (the real world): {forms.law_sentence(rec)}\n"
                          f"Why the photograph looks as it does: {c['reason']}")
        else:
            blocks.append(f"{c['id']}: {forms.form_sentence(rec, menu_of[c['id']])}\n"
                          + "\n".join(f"{i}. {s}" for i, s in enumerate(chain[c["id"]], 1)))
    return {"phenomenon": card["pair"]["phenomenon"], "law": forms.law_sentence(rec),
            "context": "\n".join(f"{i}. {k['text']}" for i, k in enumerate(card["context"], 1)),
            "versions": "\n\n".join(blocks)}


def _lines(payload: dict) -> dict[str, dict[str, str]]:
    return {lang: {v["id"]: (v.get(lang) or "").strip() for v in payload["versions"]} for lang in LANGS}


def chains(ws: Path, phen_id: str) -> dict[str, dict[str, str]]:
    """{language: {version id: line}}, written (one call) when missing, when the card, the reasoning
    or the prompt file changed, or when the last reply failed its check; an earlier record moves into
    attempts/<n>/ first. A reply that still fails its check stops the review."""
    from construction.human_review.explanation import explanation

    d, scene = run_dir(ws, phen_id), scene_dir(ws, phen_id)
    f = d / "03-causal-chain.json"
    shas = {"card_sha256": sha256_file(scene / F_SCENE), "change_lists_sha256": sha256_file(scene / F_CHANGE_LISTS),
            "prompt_file_sha256": sha256_file(CHAIN_FILE)}
    if f.exists():
        old = read_json(f)
        if all(old.get(k) == v for k, v in shas.items()) and not old.get("check_errors"):
            return _lines(old["payload"])
    card = load_card(ws, phen_id)
    rec = explanation(scene)
    ids = [c["id"] for c in golds(card)]
    payload, errors = ask.ask(d, CHAIN_STEP, CHAIN_FILE, chain_slots(card, rec, steps(ws, phen_id)), [],
                              lambda p: chain_check(p, ids))
    if f.exists():
        set_aside(d, [f.name])
    write_json(f, {**shas, "prompt_version": load_prompt(CHAIN_FILE).version, "written": stamp(),
                   "check_errors": errors, "payload": payload})
    if errors:
        raise SystemExit(f"{phen_id}: the causal chain lines failed their check: {'; '.join(errors)[:400]}")
    return _lines(payload)
