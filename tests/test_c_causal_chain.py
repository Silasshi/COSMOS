"""Causal chain lines: their check, the steps they are written from, and writing them once."""
import json

import pytest
from cosmos.io import read_json, write_json
from cosmos.paths import F_SCENE
from construction.c_generation import causal_chain as cc, instruction as ins

from test_c_fixtures import card, edit_run

EXPLAINED = {"x_kind": "ordered", "x": "the fuel", "y": "the soot", "values": [],
             "real": {"id": "m1", "subtype": "none", "form": "monotonic-increasing"},
             "forms": [{"id": "m2", "subtype": "reverse", "form": "monotonic-decreasing", "z": "", "off": "", "picture": "Blue flames."},
                       {"id": "m3", "subtype": "flatten", "form": "constant", "z": "", "off": "", "picture": "Same flames."}]}


def scene(ws, phen="phen-1"):
    d = edit_run(ws, phen)
    c = card()
    for cand, mid in zip(c["candidates"], ("m2", "m1", "m3")):
        cand["menu_id"] = mid
    c.update(pair={"phenomenon": "Flame"}, context=[{"text": "Pure oil."}, {"text": "On the ground."}])
    sd = ins.scene_dir(ws, phen)
    write_json(sd / F_SCENE, c)
    write_json(sd / cc.F_CHANGE_LISTS, {"payload": {"counterfactuals": [
        {"id": "c2", "changes": c["candidates"][0]["changes"],
         "steps": ["Fixed conditions: pure oil.", "Law under test, reversed: more fuel, less soot.", "Visible result: a blue tongue in E1."]}]}})
    return d


def test_a_line_has_three_parts_the_same_middle_and_no_cell():
    ok = {"versions": [{"id": "c1", "en": "more fuel, more soot → pure oil → yellow flame", "rl": "<a> → <b> → <c>"},
                       {"id": "c2", "en": "more fuel, less soot → pure oil → blue flame", "rl": "<d> → <b> → <e>"}]}
    assert cc.chain_check(ok, ["c1", "c2"]) == []
    assert "exactly" in cc.chain_check(ok, ["c1", "c2", "c3"])[0]
    bad = json.loads(json.dumps(ok))
    bad["versions"][1]["en"] = "more fuel, less soot → oil in the lamp → blue flame in E1"
    bad["versions"][0]["rl"] = "<a> → <b>"
    errs = cc.chain_check(bad, ["c1", "c2"])
    assert any("middle part" in e for e in errs) and any("grid cell" in e for e in errs) and any("three non-empty parts" in e for e in errs)
    bad["versions"][0]["rl"] = "<a> → <b> → " + "x" * 90
    assert any("characters" in e for e in cc.chain_check(bad, ["c1", "c2"]))


def test_the_lines_are_written_once_from_the_steps_and_kept(tmp_path, monkeypatch):
    d = scene(tmp_path)
    from construction.human_review import explanation
    monkeypatch.setattr(explanation, "explanation", lambda s: EXPLAINED)
    asked = []

    def ask(step_dir, step, prompt_file, slots, images, check):
        asked.append(slots)
        p = {"versions": [{"id": "c1", "en": "a → b → c", "rl": "<a> → <b> → <c>"}, {"id": "c2", "en": "d → b → f", "rl": "<d> → <b> → <f>"}]}
        return p, check(p)
    monkeypatch.setattr(cc.ask, "ask", ask)
    assert cc.chains(tmp_path, "phen-1") == {"en": {"c1": "a → b → c", "c2": "d → b → f"},
                                             "rl": {"c1": "<a> → <b> → <c>", "c2": "<d> → <b> → <f>"}}
    v = asked[0]["versions"]
    assert v.startswith("c1 (the real world): The larger the fuel, the larger the soot.") and "1. Fixed conditions: pure oil." in v
    assert asked[0]["context"] == "1. Pure oil.\n2. On the ground."
    cc.chains(tmp_path, "phen-1")
    assert len(asked) == 1                                                       # kept: nothing changed
    assert read_json(d / "03-causal-chain.json")["check_errors"] == []


def test_the_steps_must_be_those_the_card_was_built_from(tmp_path):
    scene(tmp_path)
    f = ins.scene_dir(tmp_path, "phen-1") / cc.F_CHANGE_LISTS
    r = read_json(f)
    r["payload"]["counterfactuals"][0]["changes"][0]["to"] = "green"
    write_json(f, r)
    with pytest.raises(SystemExit, match="not the one its scene card was built from"):
        cc.steps(tmp_path, "phen-1")
