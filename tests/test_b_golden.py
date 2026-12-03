"""Equivalence with the stored records of the rainbow phenomenon: the text filled into each model call of the
deduction steps equals the stored user text byte for byte, and the scene card is assembled as stored."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from construction.b_deduction import card as card_mod
from construction.b_deduction.change_lists import change_list_calls
from construction.b_deduction.design import design_calls
from construction.b_deduction.image_reading import read_calls
from construction.b_deduction.retrieval import expect_calls
from construction.b_deduction.screening import screen_calls
from construction.b_deduction.text_derivation import card_calls
from cosmos import csvio
from cosmos.paths import PROMPTS_ROOT  # noqa: F401

GOLDEN = Path(__file__).parent / "golden"
RUN = GOLDEN / "b" / "rainbow"
PID = "f196c18390fb0c6e"
PHEN = "phen-03486"


def jload(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture()
def ws(tmp_path):
    """A workspace holding the rainbow run folder as stored, its page and its pair.csv row."""
    run = tmp_path / "scene-design" / "runs" / PHEN
    shutil.copytree(RUN, run)
    page = jload(GOLDEN / "a" / "rainbow-page.json")
    key = hashlib.sha256(page["title"].encode("utf-8")).hexdigest()
    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / f"{key}.json").write_text(json.dumps(page), encoding="utf-8")
    row = jload(RUN / "pair-row.json")
    csvio.write_csv(tmp_path / "data-filtering" / "pair.csv", tuple(row), [row])
    (run / "candidates.jsonl").write_text(json.dumps(jload(RUN / "02c-screening" / f"{PID}.json")["candidate"]) + "\n", encoding="utf-8")
    return tmp_path


def stored(step, tag="", template="User Template"):
    hits = [c for c in jload(RUN / "calls.json") if c["step"] == step and (c["tag"] or "") == tag and c["prompt_template"] == template]
    assert hits, (step, tag, template)
    return hits


def setup(ws):
    d = ws / "scene-design" / "runs" / PHEN
    return d, jload(d / "pair-row.json")


def without_lines(text, prefixes):
    return chr(10).join(line for line in text.split(chr(10)) if not line.startswith(prefixes))


def test_card_call(ws):
    """The stored call was made with earlier wording of the four frozen question stems, which the call
    states in four lines; everything else is compared byte for byte."""
    d, row = setup(ws)
    (call,) = card_calls(ws, d, row)
    stems = ("- anomaly question:", "- law question:", "- form question, relation class:",
             "- form question, variable class:")
    got, want = call.user_text(), stored("phenomenon")[0]["user_text"]
    assert all(s in got and s in want for s in stems)
    assert without_lines(got, stems) == without_lines(want, stems)


def test_expect_call(ws):
    d, row = setup(ws)
    (call,) = expect_calls(ws, d, row)
    assert call.user_text() == stored("expect")[0]["user_text"]


def test_screen_call(ws):
    d, row = setup(ws)
    (call,) = screen_calls(ws, d, row, argparse.Namespace(original_images=[PID]))
    assert call.user_text() == stored("screen")[0]["user_text"]


def test_read_calls(ws):
    d, row = setup(ws)
    calls = {c.label: c for c in read_calls(ws, d, row, argparse.Namespace(original_image=PID))}
    for stored_call in stored("read", "round1", "User Template locate"):
        assert calls["read round1"].user_text() == stored_call["user_text"]
    for stored_call in stored("read", "round2-1", "User Template cells"):
        assert calls["read round2-1"].user_text() == stored_call["user_text"]
    assert len(calls) == 2          # the image has no description, so no caption labels


def test_design_call(ws):
    d, row = setup(ws)
    (call,) = design_calls(ws, d, row, argparse.Namespace(original_image=PID))
    assert call.user_text() == stored("design")[0]["user_text"]


def test_change_list_call(ws):
    d, row = setup(ws)
    (call,) = change_list_calls(ws, d, row, argparse.Namespace(original_image=PID))
    want = [c for c in stored("reason") if c["original_image"] == PID][0]
    # the stored call lists no facts of questions that serve "paired" on its "paired manifestations" line
    line = "paired manifestations:"
    got = call.user_text()
    assert "paired manifestations: q10, q11, q18" in got
    assert without_lines(got, (line,)) == without_lines(want["user_text"], (line,))


def test_scene_card_is_assembled_as_stored(ws, monkeypatch):
    d, row = setup(ws)
    want = jload(d / "scene-card.json")
    # the cost summary is read from the call records, which are not part of the fixture
    monkeypatch.setattr(card_mod, "usage_summary", lambda calls_dir, original_image="": want["validation"]["calls"])
    w = d / "precheck" / PID
    got = card_mod.build_card(d, row, jload(d / "01-phenomenon.json"), jload(d / "original-image.json"), PID,
                              jload(w / "03-design.json"), jload(w / "04-change-lists.json"))
    assert json.dumps(got, sort_keys=True) == json.dumps(want, sort_keys=True)
