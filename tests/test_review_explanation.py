"""The explanation the human steps show: written once from the phenomenon card, its sentences from frozen
templates, offline (the model is replaced by a function that answers from the card)."""
import json
import shutil
from pathlib import Path

import pytest

from construction.human_review import explanation as ex
from cosmos import forms
from cosmos.io import read_json, write_json
from cosmos.paths import F_CARD, F_SCENE
from cosmos.prompts import load_prompt

GOLDEN = Path(__file__).parent / "golden"

# Every (subtype, form, x kind) the phenomenon cards use.
SEEN = [("none", "monotonic-increasing", "ordered"), ("none", "monotonic-increasing", "binary"),
        ("none", "monotonic-decreasing", "ordered"), ("none", "monotonic-decreasing", "binary"),
        ("none", "step-up", "ordered"), ("none", "step-up", "binary"), ("none", "saturating-decrease", "ordered"),
        ("none", "constant", "ordered"),
        ("reverse", "monotonic-decreasing", "ordered"), ("reverse", "monotonic-decreasing", "binary"),
        ("reverse", "monotonic-increasing", "ordered"), ("reverse", "monotonic-increasing", "binary"),
        ("reverse", "step-down", "ordered"), ("reverse", "step-down", "binary"), ("reverse", "saturating-increase", "ordered"),
        ("reverse", "single-valley", "ordered"),
        ("flatten", "constant", "ordered"), ("flatten", "constant", "binary"),
        ("switch-off", "constant", "ordered"), ("switch-off", "constant", "binary"),
        ("peak", "single-peak", "ordered"), ("peak", "single-valley", "ordered"),
        ("swap-variable", "monotonic-increasing", "ordered"), ("swap-variable", "monotonic-increasing", "binary"),
        ("swap-variable", "monotonic-decreasing", "ordered"), ("swap-variable", "monotonic-decreasing", "binary"),
        ("swap-variable", "step-up", "ordered")]


@pytest.mark.parametrize("subtype,form,kind", SEEN)
def test_every_form_the_cards_use_has_one_template(subtype, form, kind):
    t = forms.template(subtype, form, kind)
    assert "{y}" in t and ("{x}" in t or "{x0}" in t)
    assert ("{z}" in t) == (subtype == "swap-variable") and ("{off}" in t) == (subtype == "switch-off")


def card_dir(tmp_path):
    d = tmp_path / "phen-1"
    menu = [{"id": "m1", "subtype": "none", "form": "monotonic-increasing", "is_real": True, "x_star": "", "null": "",
             "predicted": [{"q": "q1", "allowed": ["yellow"]}]},
            {"id": "m2", "subtype": "reverse", "form": "monotonic-decreasing", "is_real": False, "x_star": "", "null": "",
             "predicted": [{"q": "q1", "allowed": ["blue", "faint"]}, {"q": "q2", "allowed": ["yellow"]}]},
            {"id": "m3", "subtype": "flatten", "form": "constant", "is_real": False, "x_star": "", "null": "",
             "predicted": [{"q": "q1", "allowed": ["yellow"]}, {"q": "q2", "allowed": ["yellow"]}]},
            {"id": "m4", "subtype": "switch-off", "form": "constant", "is_real": False, "x_star": "", "null": "no glow at all",
             "predicted": [{"q": "q1", "allowed": ["faint"]}]},
            {"id": "m5", "subtype": "swap-variable", "form": "monotonic-increasing", "is_real": False, "x_star": "the height of the wick",
             "null": "", "predicted": [{"q": "q1", "allowed": ["yellow"]}]},
            {"id": "m6", "subtype": "peak", "form": "single-peak", "is_real": False, "x_star": "", "null": "",
             "predicted": [{"q": "q1", "allowed": ["yellow"]}]}]
    write_json(d / F_CARD, {
        "payload": {"law": {"x": {"phrase": "the fuel", "type": "binary", "values": ["alcohol", "wax"]},
                            "y": {"phrase": "the soot in the flame"}, "f": {"form": "monotonic-increasing"},
                            "target_observation": "the colour of the flames"},
                    "questionnaire": [{"id": "q1", "question": "What colour is the wax flame?"},
                                      {"id": "q2", "question": "What colour is the alcohol flame?"}],
                    "menu": menu},
        "derived": {"menu": {"m1": {"eligible": True}, "m2": {"eligible": True}, "m3": {"eligible": True},
                             "m4": {"eligible": False}, "m5": {"eligible": True}, "m6": {"eligible": False}}}})
    write_json(d / F_SCENE, {"candidates": [
        {"id": "c1", "menu_id": "m1", "role": "gold", "is_real": True, "status": "candidate"},
        {"id": "c2", "menu_id": "m4", "role": "gold", "is_real": False, "status": "candidate"},       # drawn though not eligible
        {"id": "c3", "menu_id": "m6", "role": "distractor", "is_real": False, "status": "candidate"}]})
    return d


@pytest.fixture()
def asked(monkeypatch):
    calls = []

    def ask(d, step, prompt_file, slots, images, check, **kw):
        calls.append(slots)
        ids = [line[:-1] for line in slots["versions"].split("\n") if line.endswith(":")]
        payload = {"versions": [{"id": i, "picture": f"Picture of {i}."} for i in ids]}
        return payload, check(payload)
    monkeypatch.setattr(ex.ask_mod, "ask", ask)
    return calls


def test_the_explanation_is_written_once_from_the_card_and_kept(tmp_path, asked):
    d = card_dir(tmp_path)
    rec = ex.explanation(d)
    assert [f["id"] for f in rec["forms"]] == ["m2", "m3", "m4", "m5"]          # drawable or drawn, real and distractor-only out
    assert "What colour is the wax flame? -> blue / faint" in asked[0]["versions"] and "m1:" not in asked[0]["versions"]
    assert rec["values"] == ["alcohol", "wax"] and {f["id"]: f["off"] for f in rec["forms"]}["m4"] == "no glow at all"
    assert ex.explanation(d) == rec and len(asked) == 1                         # cached


def test_the_check_wants_every_version_once_and_no_cell(tmp_path, monkeypatch):
    d = card_dir(tmp_path)

    def bad(d_, step, prompt_file, slots, images, check, **kw):
        payload = {"versions": [{"id": "m2", "picture": "The flame in B3 is blue."}]}
        return payload, check(payload)
    monkeypatch.setattr(ex.ask_mod, "ask", bad)
    with pytest.raises(SystemExit):
        ex.explanation(d)
    errs = read_json(d / ex.FILE)["check_errors"]
    assert any("versions must be exactly" in e for e in errs) and any("grid cell" in e for e in errs)


def test_the_block_reads_the_law_then_each_version_numbered_with_its_picture_indented(tmp_path, asked):
    rec = ex.explanation(card_dir(tmp_path))
    assert forms.block(rec, ["m2", "m4", "m5"]) == (
        "■ The law\nThe soot in the flame is larger with wax than with alcohol.\n\n■ What the versions change\n"
        "1. The soot in the flame is smaller with wax than with alcohol instead.\n   In the picture: Picture of m2.\n\n"
        "2. With alcohol and with wax alike, the soot in the flame stays at its switched-off level: no glow at all.\n"
        "   In the picture: Picture of m4.\n\n"
        "3. The soot in the flame no longer follows the fuel but the height of the wick: the larger the height of the wick, "
        "the larger the soot in the flame.\n   In the picture: Picture of m5.")
    assert forms.form_sentence(rec, "m2", start=False).startswith("the soot")      # after a colon


def test_every_form_of_the_closed_set_has_its_law_sentence_and_its_reversal():
    reverse = {"monotonic-increasing": "monotonic-decreasing", "step-up": "step-down", "saturating-increase": "saturating-decrease",
               "single-peak": "single-valley"}
    reverse |= {v: k for k, v in reverse.items()}
    for form in forms.F_FORMS:
        assert forms.template("none", form, "ordered")
        if form in reverse:
            assert forms.template("reverse", reverse[form], "ordered")


def test_the_text_of_the_call_and_the_record_are_the_stored_ones(tmp_path, monkeypatch):
    stored = read_json(GOLDEN / "review" / "phen-03486" / "05-explanation.json")
    d = tmp_path / "phen-03486"
    d.mkdir()
    shutil.copy(GOLDEN / "review" / "phen-03486" / F_CARD, d / F_CARD)
    shutil.copy(GOLDEN / "d" / "phen-03486" / "scene-design" / "runs" / "phen-03486" / F_SCENE, d / F_SCENE)
    sent = {}

    def ask(step_dir, step, prompt_file, slots, images, check, **kw):
        sent["text"] = load_prompt(prompt_file).fill(**slots)
        return stored["payload"], []
    monkeypatch.setattr(ex.ask_mod, "ask", ask)
    rec = ex.explanation(d)
    assert sent["text"] == (GOLDEN / "review" / "phen-03486" / "explain-user.txt").read_text(encoding="utf-8")
    keys = ("card_sha256", "x_kind", "x", "y", "values", "real", "forms", "payload")
    assert json.dumps({k: rec[k] for k in keys}) == json.dumps({k: stored[k] for k in keys})
