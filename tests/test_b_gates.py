"""Checks and derivations of the two-layer scene design (tools/02-scene-design/scene_design.py): each check passes a
well-formed reply and fires on the violation it owns; what code derives (eligibility, votes,
enough values, the real check, which candidates each picture rules out, change lists) comes out
as the rules say."""

import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from cosmos import config  # noqa: E402
from test_b_shim import dr, patch  # noqa: E402

PAGE = ("Pebbles on the beach sort by size. Only the largest stones can form a ridge at the top of the beach, "
        "and ridges are found only in some storm beaches. The pebble size increases up the beach.")
Q6 = ["among the largest stones only", "among the smallest stones only", "everywhere", "nowhere"]


def card_payload():
    return {
        "verdict": "designable", "death": "", "reason": "",
        "law": {
            "y": {"statement": "Whether a ridge forms.", "phrase": "the presence of a ridge"},
            "x": {"statement": "The size of the pebbles.", "phrase": "pebble size", "type": "continuous", "values": []},
            "f": {"statement": "Ridges form only above a size.", "form": "step-up",
                  "support": {"grounded": True, "quote": "Only the largest stones can form a ridge"}},
            "law_name": "", "chain": [{"law": "the tested law", "quantity": "the presence of a ridge", "step": "sorting"}],
            "target_observation": "the ridges along the beach",
        },
        # "only" lets in the uncaused case: large stones and yet no ridge (e1); "can" is void
        "exceptions": {"sentences": ["Only the largest stones can form a ridge at the top of the beach, and ridges are "
                                     "found only in some storm beaches."],
                       "items": [{"id": "e1", "qualifier": "found only in some storm beaches", "void": "",
                                  "counterexample": "large stones at the top of the beach and no ridge", "cause": ""},
                                 {"id": "e2", "qualifier": "can form", "void": "prediction", "counterexample": "", "cause": ""}]},
        "menu": [
            {"id": "m1", "subtype": "none", "form": "step-up", "x_star": "", "is_real": True, "hits": [], "target_present": True,
             "predicted": [{"q": "q6", "allowed": ["among the largest stones only", "nowhere"]},
                           {"q": "q7", "allowed": ["yes", "no"]}],
             "look": [{"q": "q6", "answers": ["among the largest stones only"]}]},
            {"id": "m2", "subtype": "reverse", "form": "step-down", "x_star": "", "is_real": False, "hits": [], "target_present": True,
             "predicted": [{"q": "q6", "allowed": ["among the smallest stones only"]}, {"q": "q7", "allowed": ["no"]}],
             "look": []},
            {"id": "m3", "subtype": "switch-off", "form": "constant", "x_star": "", "null": "none", "is_real": False,
             "hits": [{"case": "e1", "what": "a storm beach with no ridge", "cause": "", "excluded_by": ""}], "target_present": True,
             "predicted": [{"q": "q6", "allowed": ["nowhere"]}, {"q": "q7", "allowed": ["no"]}], "look": []},
            {"id": "m4", "subtype": "flatten", "form": "constant", "x_star": "", "is_real": False,
             "hits": [{"case": "mechanism", "what": "wave-built berms", "cause": "storm waves", "excluded_by": "a calm sea"}],
             "target_present": True,
             "predicted": [{"q": "q6", "allowed": ["everywhere"]}, {"q": "q7", "allowed": ["yes"]}], "look": []},
        ],
        "routes": [{"id": "r1", "source": "visible", "how": "the size of each pebble", "known_without_y": "one sees the stones",
                    "statement_kind": "", "axis": ""}],
        "values_needed": {"values": "small and large stones", "threshold": "both sides of the ridge size"},
        "questionnaire": [
            {"id": "q1", "kind": "locate", "of": "", "question": "Where are the smallest stones?", "options": [],
             "serves": "x-value", "x_class": "smallest"},
            {"id": "q2", "kind": "locate", "of": "", "question": "Where are the largest stones?", "options": [],
             "serves": "x-value", "x_class": "largest"},
            {"id": "q3", "kind": "per-cell", "of": "q1", "question": "Is there a ridge of stones here?",
             "options": ["yes", "no", "unclear"], "serves": "target", "x_class": ""},
            {"id": "q4", "kind": "per-cell", "of": "q2", "question": "Is there a ridge of stones here?",
             "options": ["yes", "no", "unclear"], "serves": "target", "x_class": ""},
            {"id": "q5", "kind": "whole", "of": "", "question": "Which side of the boulders is lit?",
             "options": ["left", "right", "unclear"], "serves": "exemplar", "x_class": ""},
            {"id": "q6", "kind": "whole", "of": "", "question": "Where along the beach are there ridges of stones?",
             "options": Q6 + ["unclear"], "serves": "target", "x_class": ""},
            {"id": "q7", "kind": "whole", "of": "", "question": "Is there a ridge at the top of the beach?",
             "options": ["yes", "no", "unclear"], "serves": "target", "x_class": ""},
            # a locate question may serve target: it says where the feature is, and gets no predicted answers
            {"id": "q8", "kind": "locate", "of": "", "question": "Where are there ridges of stones?", "options": [],
             "serves": "target", "x_class": ""},
        ],
    }


BANNED = ["increases with", "depends on", "proportional to"]


def test_card_check_passes_a_well_formed_card():
    assert dr.check_phenomenon(card_payload(), "the size of pebbles", PAGE, BANNED) == []


def test_y_is_not_checked_against_the_chain():
    p = card_payload()
    p["law"]["chain"][0]["quantity"] = "the deviation angle of the waves"   # the chain is kept, the y-phrase check is not
    p["law"]["chain"].append({"law": "wave run-up", "quantity": "the height of the ridge", "step": "piling"})
    assert dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED) == []


@pytest.mark.parametrize("x, phrase", [
    ("temperatures", "the metal surface temperature"),       # phen-02091: the plural of a word in -e
    ("densities of bodies", "the density of the body"),
    ("the size of pebbles", "pebble sizes"),
])
def test_the_x_phrase_may_change_the_number_of_a_word(x, phrase):
    assert dr.anchor_kept(x, phrase) == (True, [])


def test_the_x_phrase_must_keep_half_of_the_words():
    assert dr.anchor_kept("the size of pebbles", "the height of the waves") == (False, ["siz", "pebbl"])


def _swap(p):
    p["menu"][1].update(subtype="swap-variable", form="monotonic-increasing", x_star="the height of the waves")


def _whole_look(p):
    p["menu"][0]["predicted"][0]["allowed"] = list(Q6)
    p["menu"][0]["look"] = [{"q": "q6", "answers": list(Q6)}]


@pytest.mark.parametrize("mutate, expect", [
    (lambda p: p["menu"][1]["predicted"].append({"q": "q3", "allowed": ["yes"]}), "exactly one entry per whole question that serves target or paired"),
    (lambda p: p["menu"][1]["predicted"].pop(), "exactly one entry per whole question that serves target or paired"),
    (lambda p: p["menu"][1]["predicted"][0].__setitem__("allowed", ["yes", "unclear"]), "never \"unclear\""),
    (lambda p: p["menu"][1]["predicted"][0].__setitem__("allowed", []), "non-empty list"),
    (lambda p: p["menu"][0].__setitem__("look", []), "look needs"),
    (lambda p: p["menu"][1].__setitem__("look", [{"q": "q6", "answers": ["nowhere"]}]), "only for the real entry"),
    (lambda p: p["menu"][0].__setitem__("look", [{"q": "q3", "answers": ["no"]}]), "not a whole question"),
    (lambda p: p["menu"][0].__setitem__("look", [{"q": "q6", "answers": ["everywhere"]}]), "non-empty part"),
    (_whole_look, "requires nothing"),
    (lambda p: p["questionnaire"][4].__setitem__("question", "Pebble size increases with height; which side?"), "states the law"),
    (lambda p: p["menu"][3].__setitem__("predicted", copy.deepcopy(p["menu"][1]["predicted"])), "identical answers"),
    (lambda p: p["law"].__setitem__("chain", []), "law.chain needs at least one entry"),
    (lambda p: p["law"]["chain"][0].__setitem__("quantity", ""), "law.chain needs at least one entry"),
    (lambda p: p["exceptions"].__setitem__("sentences", []), "exceptions.sentences needs"),
    (lambda p: p["exceptions"]["sentences"].append("Ridges never form."), "is not an exact substring"),
    (lambda p: p["exceptions"]["items"][1].__setitem__("id", "e3"), "exception ids must run"),
    (lambda p: p["exceptions"]["items"][1].__setitem__("qualifier", ""), "qualifier is empty"),
    (lambda p: p["exceptions"]["items"][1].__setitem__("void", "rarely"), "void must be empty or one of"),
    (lambda p: p["exceptions"]["items"][1].__setitem__("cause", "a storm"), "is void"),
    (lambda p: p["exceptions"]["items"][0].__setitem__("counterexample", ""), "write its counterexample"),
    (lambda p: p["menu"][2]["hits"][0].__setitem__("case", "e2"), "case must be"),
    (lambda p: p["menu"][2]["hits"][0].__setitem__("what", ""), "what is required"),
    (lambda p: p["menu"][3]["hits"][0].__setitem__("excluded_by", ""), "needs excluded_by"),
    (lambda p: p["menu"][0]["hits"].append({"case": "mechanism", "what": "w", "cause": "", "excluded_by": ""}),
     "real entry matches no other"),
    (_swap, "at least one locate question serves x-star-value"),
    (lambda p: p["questionnaire"].pop(), "no locate question serves target"),
    (lambda p: p["questionnaire"].append({"id": "q9", "kind": "locate", "of": "", "question": "Where are the tallest waves?",
                                          "options": [], "serves": "x-star-value", "x_class": ""}), "names its x_class"),
    (lambda p: p["questionnaire"][2].__setitem__("of", "q5"), "earlier locate question"),
    (lambda p: p["routes"].append({"id": "r2", "source": "context", "how": "x", "known_without_y": "y",
                                   "statement_kind": "", "axis": ""}), "needs statement_kind and axis"),
])
def test_card_check_fires(mutate, expect):
    p = card_payload()
    mutate(p)
    errs = dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED)
    assert any(expect in e for e in errs), errs


def test_derive_card_eligibility():
    dv = dr.derive_card(card_payload())
    assert dv["menu"]["m2"]["eligible"] is True and dv["menu"]["m2"]["needs_exclusion"] == 0       # no real case
    assert dv["menu"]["m3"]["eligible"] is False and "no nameable cause" in dv["menu"]["m3"]["why"]
    assert dv["menu"]["m4"]["eligible"] is True and dv["menu"]["m4"]["needs_exclusion"] == 1       # a cause to rule out
    assert dv["death"] == ""


def test_a_form_inside_the_real_answers_is_never_drawn():
    p = card_payload()
    p["menu"][2]["hits"] = []
    dv = dr.derive_card(p)
    assert dv["menu"]["m3"]["eligible"] is False and "no picture of it breaks" in dv["menu"]["m3"]["why"]
    assert dv["menu"]["m2"]["eligible"] is True


def test_an_exception_hit_takes_the_exception_cause():
    p = card_payload()
    p["menu"][2]["hits"][0]["cause"] = "a calm spell"        # the entry's copy is not used
    assert dr.hit_cause(p, p["menu"][2]["hits"][0]) == ""
    assert dr.derive_card(p)["menu"]["m3"]["eligible"] is False
    p["exceptions"]["items"][0]["cause"] = "a calm spell"
    p["menu"][2]["hits"][0]["excluded_by"] = "a storm raged all night"
    assert dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED) == []
    assert dr.derive_card(p)["menu"]["m3"]["needs_exclusion"] == 1


def test_every_real_case_a_picture_matches_is_ruled_out_on_its_own():
    p = card_payload()
    p["menu"][3]["hits"].append({"case": "mechanism", "what": "a beach graded by a bulldozer", "cause": "earth-moving",
                                 "excluded_by": "an untouched beach"})
    assert dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED) == []
    assert dr.derive_card(p)["menu"]["m4"]["needs_exclusion"] == 2
    p["menu"][3]["hits"].append({"case": "mechanism", "what": "sorted for no known reason", "cause": "", "excluded_by": ""})
    assert dr.derive_card(p)["menu"]["m4"]["eligible"] is False      # one case with no cause is enough


def test_a_qualifier_may_be_quoted_in_parts():
    p = card_payload()
    p["exceptions"]["items"][1]["qualifier"] = "can form / found only"
    assert dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED) == []


def test_a_form_whose_target_disappears_is_a_distractor_only():
    p = card_payload()
    p["menu"][1]["target_present"] = False
    assert dr.derive_card(p)["menu"]["m2"]["eligible"] is False


def test_derive_card_on_a_card_that_is_not_designable():
    p = {"verdict": "not-designable", "death": "x-unestablishable", "menu": []}
    assert dr.derive_card(p) == {"menu": {}, "death": ""}


def test_derive_card_deaths():
    p = card_payload()
    p["menu"] = p["menu"][:2]                               # fewer than four forms is not a death
    assert dr.derive_card(p)["death"] == ""
    p = card_payload()
    for m in p["menu"][1:]:
        m["hits"] = [{"case": "e1", "what": "a storm beach", "cause": "", "excluded_by": ""}]
    assert dr.derive_card(p)["death"] == "no-gold-form"


def test_vote():
    assert all(len(p) == 2 for p in dr.READER_PAIRS.values())
    assert dr.vote(["Red", "red"]) == ("red", "2/2")              # a fact only when both readers give it
    assert dr.vote(["red", "violet"])[0] == dr.UNCLEAR
    assert dr.vote(["unclear", "unclear"])[0] == dr.UNCLEAR
    assert dr.vote(["red", ""])[0] == dr.UNCLEAR                  # a missing answer


def test_grid_and_cells(tmp_path):
    from PIL import Image

    src = tmp_path / "p.jpg"
    Image.new("RGB", (1600, 1200), (120, 140, 160)).save(src)
    cols, rows = dr.draw_grid(src, tmp_path / "grid.jpg")
    assert (cols, rows) == (8, 6) and (tmp_path / "grid.jpg").exists()
    assert dr.parse_cell("c4", cols, rows) == (2, 3) and dr.parse_cell("I1", cols, rows) is None
    dr.crop_cell(src, "H6", cols, rows, tmp_path / "crop.jpg")
    assert max(Image.open(tmp_path / "crop.jpg").size) >= 768


def facts():
    return {"grid": {"cols": 8, "rows": 6, "text": "g"}, "sentences": [
        {"n": 1, "text": "Taken after a storm.", "label": "reports-condition"},
        {"n": 2, "text": "The ridge therefore formed in a storm.", "label": "inferred-from-appearance"}],
        "facts": [
            {"id": "q1", "q": "q1", "kind": "locate", "serves": "x-value", "question": "", "answer": ["A6", "B6"]},
            {"id": "q2", "q": "q2", "kind": "locate", "serves": "x-value", "question": "", "answer": ["H1"]},
            {"id": "q3@A6", "q": "q3", "kind": "per-cell", "serves": "target", "question": "", "answer": "no"},
            {"id": "q3@B6", "q": "q3", "kind": "per-cell", "serves": "target", "question": "", "answer": dr.UNCLEAR},
            {"id": "q4@H1", "q": "q4", "kind": "per-cell", "serves": "target", "question": "", "answer": "yes"},
            {"id": "q5", "q": "q5", "kind": "whole", "serves": "exemplar", "question": "", "answer": "left"},
            {"id": "q6", "q": "q6", "kind": "whole", "serves": "target", "question": "", "answer": "among the largest stones only"},
            {"id": "q7", "q": "q7", "kind": "whole", "serves": "target", "question": "", "answer": "yes"},
            {"id": "q8", "q": "q8", "kind": "locate", "serves": "target", "question": "", "answer": ["H1"]},
        ]}


def cardv():
    rec = {"payload": card_payload()}
    rec["derived"] = dr.derive_card(rec["payload"])
    return {**dr.card_for_design(rec), "_questionnaire": rec["payload"]["questionnaire"]}


def design():
    return {
        "verdict": "designable", "death": "", "reason": "",
        "modification": {"class": "relation"},
        "candidates": [
            {"id": "c1", "menu_id": "m1", "role": "gold", "reason": "", "constant": "", "pivot": "", "refs": [],
             "x_star_values": [], "blocked_by": []},
            {"id": "c2", "menu_id": "m2", "role": "gold", "reason": "", "constant": "", "pivot": "", "refs": [],
             "x_star_values": [], "blocked_by": []},
            {"id": "c3", "menu_id": "m3", "role": "distractor", "reason": "", "constant": "absent", "pivot": "", "refs": [],
             "x_star_values": [], "blocked_by": []},
            {"id": "c4", "menu_id": "m4", "role": "gold", "reason": "", "constant": "a ridge everywhere", "pivot": "",
             "refs": ["q4@H1"], "x_star_values": [], "blocked_by": ["k1"]},
        ],
        "x": {"route": "r1", "values": [{"value": "small", "refs": ["q1"]}, {"value": "large", "refs": ["q2"]}],
              "threshold_basis": {"sides": [{"value": "small", "side": "below"}, {"value": "large", "side": "above"}],
                                  "refs": ["q1", "q2"], "sentences": []},
              "scene_fact": {"context": "", "sentences": [], "refs": []}},
        "context": [{"id": "k1", "text": "The sea was calm.", "source": "stipulation", "sentences": [], "refs": [],
                     "serves": ["form-counterfactual"]}],
        "editing": {"edit_regions": [{"of": "q2", "cells": ["H1"]}], "scene_invariants": ["q5"], "x_cues": ["q1"], "paired": []},
    }


def test_design_check_passes():
    assert dr.check_design(design(), cardv(), facts(), ["camera"], "Pebbles", "Taken after a storm.") == []


@pytest.mark.parametrize("mutate, expect", [
    (lambda s: s["candidates"][2].__setitem__("role", "gold"), "not eligible"),
    (lambda s: s["candidates"][3].__setitem__("blocked_by", []), "blocked_by lists"),
    (lambda s: s["candidates"][3].__setitem__("blocked_by", ["k1", "k1"]), "blocked_by lists"),
    (lambda s: s.__setitem__("candidates", s["candidates"][:1]), "two to four entries"),
    (lambda s: s["context"][0].__setitem__("id", "k2"), "context ids must run"),
    (lambda s: s["x"]["values"][0].__setitem__("refs", ["q3@B6"]), "unclear"),
    (lambda s: s["x"]["scene_fact"].update({"context": "k1", "sentences": [2]}), "only reports-condition"),
    (lambda s: s["x"]["scene_fact"].update({"context": "k9"}), "must be the id of one context sentence"),
    (lambda s: s["editing"]["edit_regions"][0].__setitem__("cells", ["A1"]), "among the cells voted"),
    (lambda s: s["context"][0].__setitem__("text", "The sea was calm for 12 days."), "numbers"),
    (lambda s: s["candidates"][0].__setitem__("menu_id", "m2"), "distinct menu entry"),
    (lambda s: s["x"]["threshold_basis"].update({"sides": [], "refs": []}), "the real form has a threshold"),
    (lambda s: s["editing"]["x_cues"].append("q4@H1"), "serve target or are paired"),
])
def test_design_check_fires(mutate, expect):
    s = design()
    mutate(s)
    errs = dr.check_design(s, cardv(), facts(), ["camera"], "Pebbles", "Taken after a storm.")
    assert any(expect in e for e in errs), errs


def test_missing_evidence_left_after_the_re_ask_is_a_death_not_a_mechanical_failure():
    s = design()
    s["x"]["threshold_basis"].update({"refs": [], "sentences": []})
    s["x"]["values"][0]["refs"] = ["q3@B6"]                   # a fact the readers left unclear
    errs = dr.check_design(s, cardv(), facts(), ["camera"], "Pebbles", "Taken after a storm.")
    assert len(errs) == 2 and dr.evidence_death(errs) == "x-insufficient"
    assert dr.evidence_death([e for e in errs if dr.UNCLEAR_REF in e]) == "fact-unknown"
    s["context"][0]["text"] = "The sea was calm for 12 days."   # any other fault keeps it mechanical
    assert dr.evidence_death(dr.check_design(s, cardv(), facts(), ["camera"], "Pebbles", "Taken after a storm.")) == ""
    assert dr.evidence_death([]) == ""


def test_two_candidates_are_enough():
    s = design()
    s["candidates"] = [s["candidates"][0], {**s["candidates"][1], "id": "c2"}]
    assert dr.check_design(s, cardv(), facts(), ["camera"], "Pebbles", "Taken after a storm.") == []


def test_withdrawn_design_checks_stay_withdrawn():
    s = design()
    s["x"]["values"][1]["refs"] = ["q2", "q4@H1"]            # a fact that serves target may be cited for x
    s["context"][0].update(refs=[])                           # a stipulation needs no fact behind it
    assert dr.check_design(s, cardv(), facts(), ["camera"], "Pebbles", "Taken after a storm.") == []


def binary_cardv():
    cv = cardv()
    cv["law"] = {**cv["law"], "x": {**cv["law"]["x"], "type": "binary", "values": ["small", "large"]}}
    return cv


def test_a_binary_x_may_show_one_value():
    s = design()
    s["x"]["values"] = [{"value": "large", "refs": ["q2"]}]
    assert dr.check_design(s, binary_cardv(), facts(), ["camera"], "Pebbles", "Taken after a storm.") == []
    assert dr.enough_values(s, binary_cardv())[0] is True
    for bad in ([{"value": "medium", "refs": ["q2"]}], [{"value": "large", "refs": ["q2"]}, {"value": "small", "refs": ["q1"]}]):
        s["x"]["values"] = bad
        errs = dr.check_design(s, binary_cardv(), facts(), ["camera"], "Pebbles", "Taken after a storm.")
        assert any("a binary x lists the card's values" in e for e in errs), errs


def test_enough_values():
    assert dr.enough_values(design(), cardv()) == (True, "")
    s = design()
    s["x"]["threshold_basis"]["sides"] = [{"value": "small", "side": "below"}]
    assert dr.enough_values(s, cardv())[0] is False


def monotonic_cardv():
    p = card_payload()
    p["law"]["f"]["form"] = p["menu"][0]["form"] = "monotonic-increasing"
    rec = {"payload": p}
    rec["derived"] = dr.derive_card(p)
    return {**dr.card_for_design(rec), "_questionnaire": p["questionnaire"]}


def test_a_counterfactual_short_of_values_is_dropped_not_the_original_image():
    cv = monotonic_cardv()
    s = design()
    s["x"]["threshold_basis"] = {"sides": [], "refs": [], "sentences": []}
    # the real form has no threshold, so no basis is asked for; the step-down counterfactual needed one
    errs = dr.check_design(s, cv, facts(), ["camera"], "Pebbles", "Taken after a storm.")
    assert not any("threshold" in e for e in errs), errs
    assert dr.enough_values(s, cv) == (True, "")
    menu = {m["id"]: m for m in cv["menu"]}
    short = dr.short_of_values([c for c in s["candidates"] if c["menu_id"] != "m1"], menu, s["x"], "continuous")
    assert list(short) == ["c2"] and short["c2"].startswith("dropped")
    assert "three values" in dr.values_short("single-peak", s["x"], "continuous")   # two values cannot show a peak


def peak_cardv():
    p = card_payload()
    p["law"]["f"]["form"] = p["menu"][0]["form"] = "single-peak"
    rec = {"payload": p}
    rec["derived"] = dr.derive_card(p)
    return {**dr.card_for_design(rec), "_questionnaire": p["questionnaire"]}


def test_a_real_peak_needs_only_an_ordered_pair_on_one_side_of_its_turn():
    cv, s = peak_cardv(), design()
    s["x"]["threshold_basis"] = {"sides": [], "refs": [], "sentences": []}
    assert dr.enough_values(s, cv) == (True, "")                        # two values; no third, no threshold basis
    one = copy.deepcopy(s)
    one["x"]["values"] = one["x"]["values"][:1]
    assert dr.enough_values(one, cv)[0] is False                         # still an ordered pair at least
    errs = dr.check_design(s, cv, facts(), ["camera"], "Pebbles", "Taken after a storm.")
    assert any("one side of the turn" in e for e in errs), errs          # the side must be named
    s["x"]["peak_side"] = {"side": "below", "context": "k1"}
    assert dr.check_design(s, cv, facts(), ["camera"], "Pebbles", "Taken after a storm.") == []
    for bad in ({"side": "below", "context": "k9"}, {"side": "", "context": "k1"}):
        s["x"]["peak_side"] = bad                                       # no such sentence; no side
        assert any("one side of the turn" in e for e in dr.check_design(s, cv, facts(), ["camera"], "Pebbles", "Taken after a storm."))
    s["x"]["peak_side"] = {"side": "", "context": ""}
    s["x"]["values"].append({"value": "middling", "refs": ["q1"]})       # three values may straddle the turn
    assert dr.check_design(s, cv, facts(), ["camera"], "Pebbles", "Taken after a storm.") == []
    s2 = design()
    s2["x"]["peak_side"] = {"side": "below", "context": "k1"}
    assert any("only for a real form that is a peak or valley" in e
               for e in dr.check_design(s2, cardv(), facts(), ["camera"], "Pebbles", "Taken after a storm."))
    assert "three values" in dr.values_short("single-peak", s2["x"], "continuous")   # a counterfactual peak still needs three


def test_the_screening_sheet_drops_a_threshold_the_real_form_does_not_have():
    p = card_payload()
    assert dr.card_x_for_sheet(p)[1]["threshold"] == "both sides of the ridge size"
    p["law"]["f"]["form"] = "monotonic-decreasing"
    assert dr.card_x_for_sheet(p)[1]["threshold"] == ""
    assert p["values_needed"]["threshold"] == "both sides of the ridge size"   # the card itself is not changed


def test_screening_asks_the_values_to_straddle_a_threshold_only_when_the_real_form_crosses_one():
    one_side = [{"value": "small", "route": "r1", "side": "below"}, {"value": "medium", "route": "r1", "side": "below"}]
    p = card_payload()                                                  # step-up: the values must straddle the ridge size
    xv = dr.screen_x(p)
    assert xv["threshold"] == "both sides of the ridge size"
    assert dr.score_x({"x_values_seen": [dict(e) for e in one_side]}, xv, True)["score"] == 1
    for form in dr.PEAK_FORMS:                                          # a real peak or valley: two values on one side of the turn
        p["law"]["f"]["form"] = p["menu"][0]["form"] = form
        xv = dr.screen_x(p)
        assert xv["threshold"] == "" and dr.card_x_for_sheet(p)[1]["threshold"] == "both sides of the ridge size"
        assert dr.score_x({"x_values_seen": [dict(e) for e in one_side]}, xv, True)["score"] == 2


def binary_card():
    p = card_payload()
    p["law"]["x"].update(type="binary", values=["small", "large"])
    return p


def test_values_required_follows_the_card_rule():
    p = card_payload()
    assert dr.values_required(p) == 2                                   # a reversal and a flatten may be drawn
    p["menu"][1].update(subtype="peak", form="single-valley")
    assert dr.values_required(p) == 2                                   # the flatten may still be drawn
    p["menu"][3]["target_present"] = False
    assert dr.values_required(p) == 3                                   # a valley is all that may be drawn
    p["values_needed"]["values"] = "one value is enough"                # the card's wording is not read
    assert dr.values_required(p) == 3
    assert dr.values_required(binary_card()) == 1


def test_screening_is_told_a_context_route_as_the_condition_the_benchmark_states():
    p = card_payload()
    p["routes"] += [{"id": "r2", "source": "context", "how": "a viewer is told", "known_without_y": "a surveyor knows",
                     "statement_kind": "which end of the beach the storm waves reached", "axis": "along the beach from the storm end"},
                    {"id": "r3", "source": "context", "how": "h", "known_without_y": "k", "statement_kind": "the date of the storm",
                     "axis": "none within the picture: one value for the whole beach"}]
    xv = dr.screen_x(p)
    assert xv["routes"] == [
        {"id": "r1", "source": "visible", "how": "the size of each pebble", "known_without_y": "one sees the stones"},
        {"id": "r2", "source": "context", "benchmark_states": "which end of the beach the storm waves reached",
         "axis": "along the beach from the storm end"}]                 # no how, no known_without_y
    assert (xv["required"], xv["dropped"], xv["threshold"], xv["stated"]) == (2, ["r3"], "both sides of the ridge size", False)
    p["law"]["x"].update(type="binary", values=["small", "large"])
    xv = dr.screen_x(p)                                                 # one value: nothing left out, nothing to straddle
    assert ([r["id"] for r in xv["routes"]], xv["dropped"], xv["threshold"]) == (["r1", "r2", "r3"], [], "")
    assert "axis" not in xv["routes"][1]                                # one value: no direction is needed
    assert xv["stated"] and not dr.screen_x(binary_card())["stated"]    # one value and a context route: the question states it
    sheet = dr.sheet_for_prompts({"payload": {"queries": ["q"], "feature_appearance": "f"}, "x_enough": {"values": "v"}}, xv)
    assert sheet["x_routes"] == xv["routes"] and "x_enough" not in sheet and "queries" not in sheet


@pytest.mark.parametrize("axis, whole", [
    ("x has one value for the whole picture; it does not change across the frame", True),
    ("The phase is one value for the whole of a single photograph; in a sequence it changes from frame to frame", True),
    ("Depth is mostly one value per picture. Within an underwater picture, the top is toward the sea surface", True),
    ("There is no gradient across the picture, because each photograph has one sun elevation.", True),
    ("x does not vary across the frame; the stated condition holds for the whole picture", True),
    ("No gradient: the value belongs to each plant, and the statement names the plants by their position", False),
    ("Volume differs between separate slides rather than along one direction.", False),
    ("Across the picture from the side above the stated heat source to the opposite side", False),
])
def test_a_context_route_that_gives_the_whole_picture_one_value(axis, whole):
    assert bool(dr.WHOLE_PICTURE_AXIS.search(axis)) is whole


def xv_ridge(threshold="both sides of the ridge size", required=2, stated=False):
    return {"required": required, "dropped": [], "threshold": threshold, "stated": stated,
            "routes": [{"id": "r1", "source": "visible", "how": "h", "known_without_y": "k"},
                       {"id": "r2", "source": "context", "benchmark_states": "s", "axis": "a"}]}


def screened(*values, places=(), total=5):
    """A screening reply listing (value, route, side) entries of x_values_seen and (route, where) entries of
    context_places."""
    return {"criteria": {"is_phenomenon": {"score": 2, "evidence": "e"}, "feature_visible": {"score": 2, "evidence": "e"},
                         "x_establishable": {"evidence": "e"}},
            "counterfactual_terrain": {"holds": True, "reason": "r"}, "has_text": False, "false_colour": False,
            "false_colour_basis": "", "content": "c", "total": total, "reason": "r",
            "x_values_seen": [{"value": v, "where": "w", "route": r, "how": "visible", "side": s, "basis": "b"} for v, r, s in values],
            "context_places": [{"route": r, "where": w} for r, w in places]}


def test_code_scores_criterion_3_from_the_values_listed():
    xv = xv_ridge()
    p = screened(("small stones", "r1", "below"), ("large stones", "r1", "above"))
    x = dr.score_x(p, xv, True)
    assert p["criteria"]["x_establishable"] == {"score": 2, "evidence": "e"} and list(p["criteria"]) == list(dr.CRITERIA)
    assert (x["score"], x["values"], x["places"], x["required"], x["x_asked"], p["total"]) == (2, 2, 0, 2, True, 5)
    p = screened(("small stones", "r1", "below"), ("Small stones ", "r1", "above"))     # one value written twice
    assert dr.score_x(p, xv, True)["score"] == 1 and p["total"] == 3                    # the total is capped as for a 1
    p = screened(("small stones", "r1", "below"), ("middling stones", "r1", "below"))   # both below the threshold
    assert dr.score_x(p, xv, True)["score"] == 1
    p = screened(("small stones", "r1", "below"), ("large stones", "r9", "above"))      # a route the sheet does not have
    assert dr.score_x(p, xv, True)["score"] == 1
    p = screened()
    assert dr.score_x(p, xv, True)["score"] == 0 and p["total"] == 2
    p = screened(("small stones", "r1", ""), ("large stones", "r1", ""))
    assert dr.score_x(p, xv_ridge(threshold=""), True)["score"] == 2                    # no threshold: a pair is enough
    p = screened(("small stones", "r1", ""), ("large stones", "r1", ""))
    assert dr.score_x(p, xv_ridge(threshold="", required=3), True)["score"] == 1
    p = screened(("small stones", "r1", "below"), ("large stones", "r1", "above"))
    p["counterfactual_terrain"]["holds"] = False
    dr.score_x(p, xv, True)
    assert p["total"] == 3 and dr.unsure_marks(p) == 1 and dr.passes_screen({"rejected": "", **p})   # one mark only


def test_code_counts_the_places_of_a_context_route_as_values():
    xv = xv_ridge()                                                     # a threshold to straddle: the question states sides
    p = screened(places=(("r2", "the storm end of the beach"), ("r2", "the far end")))
    x = dr.score_x(p, xv, True)
    assert (x["score"], x["values"], x["places"], p["total"]) == (2, 0, 2, 5)
    p = screened(places=(("r2", "the storm end"), ("r2", " The storm end")))           # one place written twice
    assert dr.score_x(p, xv, True)["score"] == 1 and p["total"] == 3
    p = screened(places=(("r2", "the storm end"), ("r1", "the far end")))              # r1 is no context route
    assert dr.score_x(p, xv, True)["places"] == 1
    p = screened(places=(("r2", "a"), ("r2", "b")))
    assert dr.score_x(p, xv_ridge(threshold="", required=3), True)["score"] == 1        # three needed
    p = screened(places=(("r2", "a"), ("r2", "b"), ("r2", "c")))
    assert dr.score_x(p, xv_ridge(required=3), True)["score"] == 2
    p = screened(places=(("r2", "the storm end"),))                                    # a place alone is not none
    assert dr.score_x(p, xv, True)["score"] == 1


def test_values_read_and_places_count_together():
    p = screened(("small stones", "r1", ""), places=(("r2", "the far end"),))          # one of each makes two
    x = dr.score_x(p, xv_ridge(threshold=""), True)
    assert (x["score"], x["values"], x["places"], p["total"]) == (2, 1, 1, 5)
    p = screened(("small stones", "r1", ""), places=(("r2", "the far end"),))
    assert dr.score_x(p, xv_ridge(threshold="", required=3), True)["score"] == 1        # three needed
    p = screened(("small stones", "r1", ""), ("large stones", "r1", ""), places=(("r2", "the far end"),))
    assert dr.score_x(p, xv_ridge(threshold="", required=3), True)["score"] == 2


def test_a_place_fills_the_side_of_the_threshold_the_values_read_leave_empty():
    xv = xv_ridge()                                                     # step-up: the values must straddle the ridge size
    p = screened(("small stones", "r1", "below"), places=(("r2", "the storm end"),))   # the place is stated above
    x = dr.score_x(p, xv, True)
    assert (x["score"], x["straddles"]) == (2, True)
    p = screened(("small stones", "r1", "below"), ("middling stones", "r1", "below"), places=(("r2", "the storm end"),))
    assert dr.score_x(p, xv, True)["score"] == 2                        # two below, the place above
    p = screened(("small stones", "r1", "below"), ("middling stones", "r1", "below"))
    x = dr.score_x(p, xv, True)
    assert (x["score"], x["straddles"]) == (1, False)                   # no place to fill the side above
    p = screened(("small stones", "r1", "below"), ("large stones", "r1", "above"), places=(("r2", "the storm end"),))
    assert dr.score_x(p, xv_ridge(required=3), True)["score"] == 2      # both sides read; the place is a third value


def test_a_card_whose_one_value_the_question_states_scores_2_without_being_asked():
    xv = xv_ridge(threshold="", required=1, stated=True)
    p = screened()
    del p["counterfactual_terrain"], p["x_values_seen"], p["context_places"], p["criteria"]["x_establishable"]
    assert dr.check_screening(p, "", xv, terrain=False) == []           # nothing about x is checked
    x = dr.score_x(p, xv, terrain=False)
    assert (x["score"], x["x_asked"]) == (2, False)
    assert p["criteria"]["x_establishable"] == {"score": 2, "evidence": dr.X_NOT_ASKED} and list(p["criteria"]) == list(dr.CRITERIA)
    assert p["total"] == 5 and dr.passes_screen({"rejected": "", **p})


def test_the_x_stated_reply_keeps_nothing_about_x():
    schema = dr.SCHEMAS["screen-x-stated"]
    assert schema["required"] == [k for k in dr.SCHEMAS["screen-one-value"]["required"] if k not in ("x_values_seen", "context_places")]
    assert schema["properties"]["criteria"]["required"] == ["is_phenomenon", "feature_visible"]
    p = screened(("large stones", "r1", ""), places=(("r2", "the far end"),))
    del p["counterfactual_terrain"]
    fitted, errors = dr.fit_schema(p, schema)                          # what the model writes about x anyway is dropped
    assert errors == [] and "x_values_seen" not in fitted and "x_establishable" not in fitted["criteria"]


def test_the_three_screening_templates_take_the_same_slots():
    slots = {k: "s" for k in ("phenomenon", "defining_feature", "variable", "expectation_sheet", "source_title", "source_description")}
    for template in ("User Template", "User Template one value", "User Template x stated"):
        dr.load_prompt(dr.PROMPTS / "image-screening.md", template).fill(**slots)


def test_the_terrain_is_not_asked_of_a_one_value_card_and_not_asked_never_means_does_not_hold():
    xv = {**xv_ridge(threshold="", required=1), "routes": xv_ridge()["routes"][:1]}   # read from the picture: no context route
    p = screened(("entombed wood", "r1", ""))
    del p["counterfactual_terrain"]
    assert dr.check_screening(p, "", xv, terrain=False) == []
    x = dr.score_x(p, xv, terrain=False)
    assert p["counterfactual_terrain"] == {"holds": None, "reason": dr.TERRAIN_NOT_ASKED} and x["terrain_asked"] is False
    assert dr.passes_screen({"rejected": "", **p}) and p["total"] == 5
    assert any("counterfactual_terrain" in e for e in dr.check_screening(p, "", xv, terrain=True))   # asked: it is answered


def original_image_files(d, cands):
    """A small image file for each candidate: screening opens the original image to scale it down."""
    from PIL import Image
    (d / "candidates").mkdir(exist_ok=True)
    for c in cands:
        Image.new("RGB", (8, 8)).save(d / "candidates" / c["local_file"])


@pytest.mark.parametrize("size, fmt, sent", [
    ((1600, 1200), "JPEG", (1024, 768)),
    ((900, 2400), "PNG", (384, 1024)),
    ((1024, 700), "JPEG", None),                                # already short enough: the stored file itself
])
def test_screening_sends_the_original_image_scaled_down_to_its_long_side(tmp_path, size, fmt, sent):
    from PIL import Image
    src = tmp_path / ("a.jpg" if fmt == "JPEG" else "a.png")
    Image.new("RGB", size, (200, 100, 50)).save(src, format=fmt)
    (tmp_path / "out").mkdir()
    assert dr.scaled_down(src, None, tmp_path / "out") == src                # a setting without a long side: as stored
    got = dr.scaled_down(src, dr.SCREEN["long_side"], tmp_path / "out")
    if sent is None:
        assert got == src
    else:
        with Image.open(got) as im:
            assert (got.name, im.format, im.size) == (src.name, fmt, sent)
        with Image.open(src) as im:
            assert im.size == size                              # the stored candidate is untouched


def entry(ip, fv, xe, holds=True, rejected=""):
    return {"criteria": {"is_phenomenon": {"score": ip}, "feature_visible": {"score": fv}, "x_establishable": {"score": xe}},
            "counterfactual_terrain": {"holds": holds}, "rejected": rejected}


@pytest.mark.parametrize("r, marks, passes", [
    (entry(2, 2, 2), 0, True),
    (entry(2, 2, 2, holds=None), 0, True),                       # a terrain not asked is no mark
    (entry(2, 2, 2, holds=False), 1, True),                      # a terrain that does not hold is one mark, no reject
    (entry(1, 2, 2), 1, True),
    (entry(2, 1, 2, holds=None), 1, True),
    (entry(2, 2, 1), 1, True),
    (entry(1, 1, 2), 2, True),
    (entry(2, 1, 2, holds=False), 2, True),
    (entry(1, 1, 1), 3, False),                                  # three marks
    (entry(1, 2, 1, holds=False), 3, False),
    (entry(1, 1, 1, holds=None), 3, False),
    (entry(2, 2, 0), 0, False),                                  # any 0
    (entry(0, 2, 2, holds=None), 0, False),
    (entry(1, 0, 2), 1, False),
    (entry(2, 2, 2, rejected="text in picture"), 0, False),      # a hard reject
    (entry(2, 2, 2, rejected="false colour per source"), 0, False),
    (entry(1, 2, 2, rejected="not screened: the first 3 candidates from q show something else"), 1, False),
    ({"criteria": None, "counterfactual_terrain": None, "rejected": ""}, 0, False),   # not judged
])
def test_an_original_image_passes_the_screen_with_at_most_two_unsure_marks(r, marks, passes):
    assert dr.unsure_marks(r) == marks and dr.passes_screen(r) is passes


def test_the_ranking_puts_the_original_images_that_pass_in_tiers_of_unsure_marks(tmp_path, monkeypatch, capsys):
    d = tmp_path / "phen-1"
    (d / dr.D_SCREEN).mkdir(parents=True)
    cands = [{"original_image_id": f"{i}" * 64, "local_file": f"{i}.jpg", "origin": "page", "source": "commons",
              "file_title": f"F{i}", "title": "", "description": ""} for i in range(6)]
    (d / "candidates.jsonl").write_text("".join(json.dumps(c) + "\n" for c in cands), encoding="utf-8")
    original_image_files(d, cands)
    (d / dr.F_EXP).write_text(json.dumps({"verdict": "ok", "payload": {}}), encoding="utf-8")
    (d / dr.F_CARD).write_text(json.dumps({"verdict": "designable", "payload": binary_card()}), encoding="utf-8")
    monkeypatch.setattr(config, "workspace", lambda: tmp_path)
    patch(monkeypatch, "step_dir", lambda ws, phen: ({"phenomenon": "P", "defining_feature": "f", "variable": "v"}, d))

    def reply(ip, fv, values, total, text=False):
        p = screened(*((("large stones", "r1", ""),) if values else ()), total=total)
        p["criteria"]["is_phenomenon"]["score"], p["criteria"]["feature_visible"]["score"] = ip, fv
        p["has_text"] = text
        return p

    replies = {"0.jpg": reply(2, 2, True, 2),           # full score, low total
               "1.jpg": reply(1, 1, True, 3),           # two marks, the highest total among the unsure
               "2.jpg": reply(1, 2, True, 2),           # one mark
               "3.jpg": reply(2, 2, True, 5),           # full score
               "4.jpg": reply(2, 2, False, 2),          # x has no value: 0, fails
               "5.jpg": reply(2, 2, True, 5, text=True)}   # hard-rejected
    patch(monkeypatch, "ask", lambda d_, step, prompt, slots, images, check, **k: (copy.deepcopy(replies[images[0].name]), []))
    args = SimpleNamespace(phen="phen-1", redo=False, jobs=1, k=0, no_prune=True, original_images=None)
    dr.cmd_screen(args)
    ranking = json.loads((d / "ranking.json").read_text(encoding="utf-8"))
    assert [r["original_image_id"][0] for r in ranking] == ["3", "0", "2", "1", "4", "5"]   # by marks, then total; failures last
    assert [r["unsure"] for r in ranking] == [0, 0, 1, 2, 0, 0]
    assert "VERDICT" not in capsys.readouterr().out
    assert [r["original_image_id"][0] for r in dr.screened(d)] == ["3", "0", "2", "1"]
    replies.update({k: reply(1, 1, False, 2) for k in replies})                      # none passes now
    args.redo = True
    dr.cmd_screen(args)
    assert "VERDICT: no candidate passes the screen -> no-original-image" in capsys.readouterr().out


def test_a_ranking_written_before_the_tiers_is_taken_in_tier_order(tmp_path):
    old = [{**entry(1, 1, 2), "original_image_id": "a" * 64, "rank": 1}, {**entry(2, 2, 2), "original_image_id": "b" * 64, "rank": 2},
           {**entry(1, 2, 2), "original_image_id": "c" * 64, "rank": 3}, {**entry(2, 2, 2), "original_image_id": "d" * 64, "rank": 4},
           {**entry(1, 1, 1), "original_image_id": "e" * 64, "rank": 5}]
    (tmp_path / "ranking.json").write_text(json.dumps(old), encoding="utf-8")
    assert [r["original_image_id"][0] for r in dr.screened(tmp_path)] == ["b", "d", "c", "a"]   # within a tier, as ranked


def test_the_precheck_pool_takes_every_full_score_original_image_and_at_most_seven_unsure_ones():
    full = [{**entry(2, 2, 2), "original_image_id": f"f{i}" * 32} for i in range(3)]
    unsure = [{**entry(1, 2, 2), "original_image_id": f"u{i}" * 32} for i in range(10)]
    ids = lambda rs: [r["original_image_id"][:2] for r in rs]                     # noqa: E731
    assert dr.UNSURE_TRIES == 7
    assert ids(dr.precheck_pool(full + unsure, {})) == ids(full + unsure[:7])
    tried = {r["original_image_id"][:16]: {"state": "dead"} for r in unsure[3:10:2]}   # u3 u5 u7 u9 tried already
    assert ids(dr.precheck_pool(full + unsure, tried)) == ["f0", "f1", "f2", "u0", "u1", "u2", "u3", "u5", "u7", "u9"]
    tried.update({r["original_image_id"][:16]: {"state": "dead"} for r in unsure[:4]})   # seven tried: only the tried stay
    assert ids(dr.precheck_pool(full + unsure, tried)) == ["f0", "f1", "f2", "u0", "u1", "u2", "u3", "u5", "u7", "u9"]


@pytest.mark.parametrize("mutate, expect", [
    (lambda p: p["x_values_seen"][0].update(route="r9"), "route must be the id"),
    (lambda p: p["x_values_seen"][0].update(how="context"), "how must be one of"),      # a context route gives places
    (lambda p: p["x_values_seen"][1].update(route="r2"), "a context route gives places"),
    (lambda p: p["x_values_seen"][0].update(side=""), 'side must be "below" or "above"'),
    (lambda p: p["x_values_seen"][1].update(how="source", basis="not there"), "exact substring"),
    (lambda p: p["context_places"][0].update(route="r1"), "one of the sheet's context routes"),
    (lambda p: p["context_places"][0].update(where=" "), "where is empty"),
    (lambda p: p["criteria"]["is_phenomenon"].update(score=1), "at most 3"),
    (lambda p: p["criteria"]["x_establishable"].update(evidence=""), "x_establishable.evidence is empty"),
])
def test_the_screening_check_ties_each_value_to_a_route(mutate, expect):
    ok = screened(("small stones", "r1", "below"), ("large stones", "r1", "above"), places=(("r2", "the storm end"),))
    assert dr.check_screening(ok, "the description", xv_ridge(), True) == []              # criterion 3 has no score to give
    ok["x_values_seen"][1].update(route="r2", how="source", basis="description")          # a context route's value by the source
    assert dr.check_screening(ok, "the description", xv_ridge(), True) == []
    ok["x_values_seen"][1].update(route="r1", how="visible", basis="b")
    mutate(ok)
    assert any(expect in e for e in dr.check_screening(ok, "the description", xv_ridge(), True))


def test_a_value_has_no_side_when_there_is_no_threshold():
    p = screened(("small stones", "r1", "below"))
    assert any("side must be empty" in e for e in dr.check_screening(p, "", xv_ridge(threshold=""), True))


def test_a_card_that_needs_one_value_is_screened_without_the_terrain(tmp_path, monkeypatch):
    d = tmp_path / "phen-1"
    (d / dr.D_SCREEN).mkdir(parents=True)
    c = {"original_image_id": "a" * 64, "local_file": "a.jpg", "origin": "page", "source": "commons", "file_title": "F", "title": "",
         "description": ""}
    (d / "candidates.jsonl").write_text(json.dumps(c) + "\n", encoding="utf-8")
    original_image_files(d, [c])
    (d / dr.F_EXP).write_text(json.dumps({"verdict": "ok", "payload": {}}), encoding="utf-8")
    (d / dr.F_CARD).write_text(json.dumps({"verdict": "designable", "payload": binary_card()}), encoding="utf-8")
    monkeypatch.setattr(config, "workspace", lambda: tmp_path)
    patch(monkeypatch, "step_dir", lambda ws, phen: ({"phenomenon": "P", "defining_feature": "f", "variable": "v"}, d))
    asked = []

    def ask(d_, step, prompt, slots, images, check, **k):
        asked.append((k["template"], k["schema"], json.loads(slots["expectation_sheet"])))
        p = screened(("large stones", "r1", ""))
        if k["schema"] != "screen":
            del p["counterfactual_terrain"]
        if k["schema"] == "screen-x-stated":
            del p["x_values_seen"], p["context_places"], p["criteria"]["x_establishable"]
        return p, check(p)

    patch(monkeypatch, "ask", ask)
    args = SimpleNamespace(phen="phen-1", redo=False, jobs=1, k=0, no_prune=False, original_images=None)
    dr.cmd_screen(args)
    assert asked[0][:2] == ("User Template one value", "screen-one-value") and asked[0][2]["x_threshold"] == ""
    rec = json.loads((d / dr.D_SCREEN / f"{'a' * 16}.json").read_text(encoding="utf-8"))
    assert rec["check_errors"] == [] and rec["payload"]["counterfactual_terrain"]["holds"] is None
    assert rec["x_count"]["score"] == 2 and rec["payload"]["criteria"]["x_establishable"]["score"] == 2
    assert dr.passes_screen(json.loads((d / "ranking.json").read_text(encoding="utf-8"))[0])
    (d / dr.F_CARD).write_text(json.dumps({"verdict": "designable", "payload": card_payload()}), encoding="utf-8")
    args.redo = True
    dr.cmd_screen(args)                                                  # a pair is needed: the terrain is asked
    assert asked[1][:2] == ("User Template", "screen") and asked[1][2]["x_threshold"] == "both sides of the ridge size"
    assert dr.SCHEMAS["screen-one-value"]["required"] == [k for k in dr.SCHEMAS["screen"]["required"] if k != "counterfactual_terrain"]
    stated = binary_card()                                               # one value and a context route: x is not asked
    stated["routes"].append({"id": "r2", "source": "context", "how": "h", "known_without_y": "k",
                             "statement_kind": "which beach the storm reached", "axis": ""})
    (d / dr.F_CARD).write_text(json.dumps({"verdict": "designable", "payload": stated}), encoding="utf-8")
    dr.cmd_screen(args)
    assert asked[2][:2] == ("User Template x stated", "screen-x-stated")
    rec = json.loads((d / dr.D_SCREEN / f"{'a' * 16}.json").read_text(encoding="utf-8"))
    assert rec["check_errors"] == [] and rec["x_count"]["score"] == 2 and rec["x_count"]["x_asked"] is False
    assert rec["payload"]["criteria"]["x_establishable"] == {"score": 2, "evidence": dr.X_NOT_ASKED}
    assert dr.passes_screen(json.loads((d / "ranking.json").read_text(encoding="utf-8"))[0])


def test_screening_asks_through_the_screen_setting(tmp_path, monkeypatch):
    d = tmp_path / "phen-1"
    (d / dr.D_SCREEN).mkdir(parents=True)
    c = {"original_image_id": "a" * 64, "local_file": "a.jpg", "origin": "page", "source": "commons", "file_title": "F", "title": "",
         "description": ""}
    (d / "candidates.jsonl").write_text(json.dumps(c) + "\n", encoding="utf-8")
    original_image_files(d, [c])
    (d / dr.F_EXP).write_text(json.dumps({"verdict": "ok", "payload": {}}), encoding="utf-8")
    (d / dr.F_CARD).write_text(json.dumps({"verdict": "designable", "payload": binary_card()}), encoding="utf-8")
    monkeypatch.setattr(config, "workspace", lambda: tmp_path)
    patch(monkeypatch, "step_dir", lambda ws, phen: ({"phenomenon": "P", "defining_feature": "f", "variable": "v"}, d))
    from PIL import Image
    Image.new("RGB", (2000, 1000)).save(d / "candidates" / "a.jpg")
    asked = []

    def ask(d_, step, prompt, slots, images, check, **k):
        with Image.open(images[0]) as im:
            asked.append((k["reader"], im.size))
        p = screened(("large stones", "r1", ""))
        del p["counterfactual_terrain"]
        return p, check(p)

    patch(monkeypatch, "ask", ask)
    args = SimpleNamespace(phen="phen-1", redo=True, jobs=1, k=0, no_prune=False, original_images=None)
    default = dr.SCREEN
    dr.cmd_screen(args)
    other = {"channel": "openai", "model": "gpt-6-luna", "effort": "medium", "long_side": None}
    patch(monkeypatch, "SCREEN", other)
    dr.cmd_screen(args)
    assert asked == [(default, (1024, 512)), (other, (2000, 1000))]   # the setting, read when the step runs, sizes the original image sent


def test_a_query_whose_first_original_images_show_something_else_is_screened_no_further():
    def cand(pid, origin, source="commons"):
        return {"original_image_id": pid, "origin": origin, "source": source}

    cands = ([cand(f"a{i}", "category:Seedlings") for i in range(5)] + [cand(f"b{i}", "search:root hair") for i in range(5)]
             + [cand(f"c{i}", "category:Root hairs") for i in range(3)]
             + [cand(f"p{i}", "page") for i in range(5)] + [cand("l0", "gallery:root hair", "local")])
    groups = dr.by_query(cands)
    assert set(groups) == {"category:Seedlings", "search:root hair", "category:Root hairs"}   # page and local always screened
    score = lambda s: {"criteria": {"is_phenomenon": {"score": s}}}
    payloads = {"a0": score(0), "a1": score(0), "a2": score(0),
                "b0": score(0), "b1": score(2), "b2": score(0),
                "c0": score(0), "c1": score(0), "c2": score(0)}
    assert dr.pruned_queries(groups, payloads) == {"category:Seedlings"}   # c has nothing left to save
    payloads["a1"] = {}   # a failed call never counts as showing something else
    assert dr.pruned_queries(groups, payloads) == set()


def test_no_prune_screens_the_rest_of_a_pruned_query(tmp_path, monkeypatch):
    d = tmp_path / "phen-1"
    (d / dr.D_SCREEN).mkdir(parents=True)
    cands = [{"original_image_id": str(i) * 64, "local_file": f"{i}.jpg", "origin": "category:C", "source": "commons",
              "file_title": f"F{i}", "title": "", "description": ""} for i in range(5)]
    (d / "candidates.jsonl").write_text("".join(json.dumps(c) + "\n" for c in cands), encoding="utf-8")
    original_image_files(d, cands)
    (d / dr.F_EXP).write_text(json.dumps({"verdict": "ok", "payload": {}}), encoding="utf-8")
    (d / dr.F_CARD).write_text(json.dumps({"verdict": "designable", "payload": binary_card()}), encoding="utf-8")
    monkeypatch.setattr(config, "workspace", lambda: tmp_path)
    patch(monkeypatch, "step_dir", lambda ws, phen: ({"phenomenon": "P", "defining_feature": "f", "variable": "v"}, d))
    not_it ={"criteria": {k: {"score": 0, "evidence": "e"} for k in dr.CRITERIA}, "total": 1,
              "counterfactual_terrain": {"holds": False, "reason": "r"}, "has_text": False, "false_colour": False}
    asked = []
    patch(monkeypatch, "ask", lambda d_, step, prompt, slots, images, check, **k: (asked.append(images[0].name), (not_it, []))[1])
    args = SimpleNamespace(phen="phen-1", redo=False, jobs=1, k=0, no_prune=False)
    dr.cmd_screen(args)
    assert sorted(asked) == ["0.jpg", "1.jpg", "2.jpg"]                      # the default prunes the query after three
    args.no_prune = True
    dr.cmd_screen(args)
    assert sorted(asked) == ["0.jpg", "1.jpg", "2.jpg", "3.jpg", "4.jpg"]    # only the two pruned ones are asked now
    ranking = json.loads((d / "ranking.json").read_text(encoding="utf-8"))
    assert all(not r["rejected"] for r in ranking) and len(ranking) == 5


def test_original_images_screens_only_the_original_images_named_and_ranks_the_whole_pool_again(tmp_path, monkeypatch):
    d = tmp_path / "phen-1"
    (d / dr.D_SCREEN).mkdir(parents=True)
    cands = [{"original_image_id": f"{i:x}" * 64, "local_file": f"{i}.jpg", "origin": "category:C", "source": "commons",
              "file_title": f"F{i}", "title": "", "description": ""} for i in range(5)]
    (d / "candidates.jsonl").write_text("".join(json.dumps(c) + "\n" for c in cands), encoding="utf-8")
    original_image_files(d, cands)
    (d / dr.F_EXP).write_text(json.dumps({"verdict": "ok", "payload": {}}), encoding="utf-8")
    (d / dr.F_CARD).write_text(json.dumps({"verdict": "designable", "payload": binary_card()}), encoding="utf-8")
    monkeypatch.setattr(config, "workspace", lambda: tmp_path)
    patch(monkeypatch, "step_dir", lambda ws, phen: ({"phenomenon": "P", "defining_feature": "f", "variable": "v"}, d))

    def payload(total):
        return screened(("large stones", "r1", ""), total=total)

    asked, totals = [], {"0.jpg": 3, "1.jpg": 4, "2.jpg": 2, "3.jpg": 1, "4.jpg": 1}
    patch(monkeypatch, "ask", lambda d_, step, prompt, slots, images, check, **k: (
        asked.append(images[0].name), (payload(totals[images[0].name]), []))[1])
    args = SimpleNamespace(phen="phen-1", redo=False, jobs=1, k=0, no_prune=True, original_images=None)
    dr.cmd_screen(args)
    (d / dr.D_SCREEN / f"{'4' * 16}.json").unlink()                     # an original image with no record keeps its ranking entry
    first = [r["original_image_id"][0] for r in json.loads((d / "ranking.json").read_text(encoding="utf-8"))]
    assert first == ["1", "0", "2", "3", "4"]
    asked.clear()
    totals.update({"2.jpg": 5, "3.jpg": 5})
    args.original_images = ["2" * 16, "3" * 64]                                  # a 16-character id and a full id
    dr.cmd_screen(args)
    assert sorted(asked) == ["2.jpg", "3.jpg"]                          # only these two are asked
    retired = d / dr.D_SCREEN / "attempts" / "1"
    assert sorted(p.name for p in retired.glob("*.json")) == [f"{'2' * 16}.json", f"{'3' * 16}.json"]
    assert json.loads((retired / f"{'2' * 16}.json").read_text(encoding="utf-8"))["payload"]["total"] == 2
    ranking = json.loads((d / "ranking.json").read_text(encoding="utf-8"))
    assert [r["original_image_id"][0] for r in ranking] == ["2", "3", "1", "0", "4"]   # ranked again with the new totals
    assert (d / "attempts" / "1" / "ranking.json").exists()             # the earlier ranking is kept
    asked.clear()
    args.original_images = ["9" * 16]                                            # names no original image of the pool: nothing is screened
    with pytest.raises(SystemExit):
        dr.cmd_screen(args)
    assert asked == []
    args.original_images = ["0,1"]                                               # commas separate too
    dr.cmd_screen(args)
    assert sorted(asked) == ["0.jpg", "1.jpg"]


def test_real_check_looks_only_at_whole_picture_questions():
    assert dr.real_check(cardv(), facts()) == ("", [], [])
    f = facts()
    f["facts"][2]["answer"] = "yes"                         # a per-cell answer never judges the law
    assert dr.real_check(cardv(), f) == ("", [], [])
    f["facts"][6]["answer"] = "everywhere"                  # q6 disagrees, q7 agrees: q6 is set aside
    death, notes, aside = dr.real_check(cardv(), f)
    assert aside == ["q6"] and death == "real-look-missing"  # and the look lived only on q6
    cv = cardv()
    cv["menu"][0]["predicted"][1]["allowed"] = ["yes"]
    f["facts"][7]["answer"] = "no"                          # no target question agrees
    assert dr.real_check(cv, f)[0] == "real-mismatch"
    f = facts()
    f["facts"][6]["answer"] = "nowhere"                     # breaks no law, but shows nothing of it
    assert dr.real_check(cardv(), f)[0] == "real-look-missing"
    f["facts"][6]["answer"] = dr.UNCLEAR
    assert dr.real_check(cardv(), f)[0] == "real-look-missing"


def test_cells_in_two_classes_of_x_are_no_evidence():
    assert dr.x_ambiguous_cells(card_payload()["questionnaire"], {"q1": ["A6", "H1"], "q2": ["H1"]}) == ["H1"]
    f = facts()
    f["facts"][2].update(answer="yes", x_ambiguous=True)
    assert not dr.usable_fact(f["facts"][2])
    assert "q3@A6" not in dr.fact_lines(f, with_votes=False) and "q3@B6" in dr.fact_lines(f, with_votes=False)


def menu_of(cv):
    return {m["id"]: m for m in cv["menu"]}


def counterfactual_candidates():
    return [c for c in design()["candidates"] if c["menu_id"] != "m1"]


def test_decisions_on_the_real_original_image():
    cv = cardv()
    menu, real, cands = menu_of(cv), dr.real_entry(cv), counterfactual_candidates()
    assert dr.decide_before_change_lists(cands, menu, cv, facts()) == {}
    menu["m3"] = {**menu["m3"], "predicted": copy.deepcopy(real["predicted"])}
    assert dr.decide_before_change_lists(cands, menu, cv, facts())["c3"].startswith("dropped")   # a second right answer
    f = facts()
    f["facts"][6]["answer"] = dr.UNCLEAR                    # q6 unread: only q7 = yes is left
    st = dr.decide_before_change_lists(cands, menu_of(cardv()), cardv(), f)
    assert st["c2"].startswith("distractor")                # ruled out by q7, but nothing readable breaks the real law
    assert st["c4"].startswith("dropped")                   # q7 = yes fits the flatten world too
    assert "c3" not in st


def reason_reply():
    return {"counterfactuals": [
        {"id": "c2", "steps": ["a", "b"], "pivot_step": 1, "derivable": True, "reason": "",
         "changes": [{"fact": "q3@A6", "to": "yes", "appearance": "a low ridge of small stones", "like": "q5"},
                     {"fact": "q4@H1", "to": "no", "appearance": "loose large stones, no ridge", "like": ""},
                     {"fact": "q7", "to": "no", "appearance": "the top of the beach is loose large stones", "like": ""},
                     {"fact": "q6", "to": "among the smallest stones only", "appearance": "ridges lie among the small stones",
                      "like": ""}]},
        {"id": "c4", "steps": ["a"], "pivot_step": 0, "derivable": True, "reason": "",
         "changes": [{"fact": "q3@A6", "to": "yes", "appearance": "a ridge of small stones", "like": ""},
                     {"fact": "q7", "to": "yes", "appearance": "", "like": ""},
                     {"fact": "q6", "to": "everywhere", "appearance": "a ridge runs the length of the beach", "like": ""}]},
    ]}


def cf():
    return [c for c in design()["candidates"] if c["id"] in ("c2", "c4")]


def test_decisions_on_gold_pictures():
    menu, cands = menu_of(cardv()), counterfactual_candidates()
    r = reason_reply()["counterfactuals"]
    assert dr.decide_after_change_lists(cands, cf(), menu, facts(), r, {}) == {}
    r[0]["derivable"] = False
    assert dr.decide_after_change_lists(cands, cf(), menu, facts(), r, {})["c2"].startswith("distractor")
    menu["m4"] = {**menu["m4"], "predicted": [{"q": "q6", "allowed": ["everywhere", "among the smallest stones only"]},
                                               {"q": "q7", "allowed": ["yes", "no"]}]}
    st = dr.decide_after_change_lists(cands, cf(), menu, facts(), reason_reply()["counterfactuals"], {})
    assert st == {"c4": "dropped: it also explains the changed picture of c2"}


def test_reason_check_passes():
    assert dr.check_change_lists(reason_reply(), cf(), cardv(), facts(), design(), ["more"]) == []
    r = reason_reply()
    r["counterfactuals"][0]["changes"][1]["to"] = "yes"     # per-cell values are not checked against allowed answers
    assert dr.check_change_lists(r, cf(), cardv(), facts(), design(), ["more"]) == []


@pytest.mark.parametrize("mutate, expect", [
    (lambda r: r["counterfactuals"][0]["changes"].pop(), "need an entry, changed or kept"),   # q6 has no entry
    (lambda r: r["counterfactuals"][0]["changes"][0].__setitem__("fact", "q5"), "neither a target"),
    (lambda r: r["counterfactuals"][0]["changes"][1].__setitem__("like", "q3@B6"), "readable fact"),
    (lambda r: r["counterfactuals"][1]["changes"][0].__setitem__("appearance", "more stones"), "comparatives"),
    (lambda r: r["counterfactuals"][1]["changes"][0].__setitem__("to", "maybe"), "can only change to"),
    (lambda r: r["counterfactuals"].reverse(), "exactly"),
    (lambda r: r["counterfactuals"][0]["changes"].append({"fact": "q8", "to": "A6, Z9", "appearance": "a ridge", "like": ""}),
     "is a locate fact; to lists the grid cells"),
    (lambda r: r["counterfactuals"][0]["changes"].append({"fact": "q2", "to": "A1", "appearance": "large stones", "like": ""}),
     "neither a target fact"),
])
def test_reason_check_fires(mutate, expect):
    r = reason_reply()
    mutate(r)
    errs = dr.check_change_lists(r, cf(), cardv(), facts(), design(), ["more"])
    assert any(expect in e for e in errs), errs


def test_an_invariant_never_changes():
    r = reason_reply()
    r["counterfactuals"][0]["changes"][0]["like"] = ""
    r["counterfactuals"][0]["changes"].append({"fact": "q5", "to": "right", "appearance": "lit from the right", "like": ""})
    errs = dr.check_change_lists(r, cf(), cardv(), facts(), design(), ["more"])
    assert any("q5 is an invariant" in e for e in errs), errs


def test_a_feature_that_moves_names_its_new_cells():
    r = reason_reply()
    r["counterfactuals"][0]["changes"].append({"fact": "q8", "to": "a6, B6", "appearance": "ridges lie at the foot of the beach",
                                               "like": ""})
    r["counterfactuals"][1]["changes"].append({"fact": "q8", "to": "H1", "appearance": "", "like": ""})   # kept
    assert dr.check_change_lists(r, cf(), cardv(), facts(), design(), ["more"]) == []
    assert dr.grid_cells(facts())[:2] == ["A1", "B1"] and len(dr.grid_cells(facts())) == 48


def test_a_derived_picture_that_misses_the_card_is_demoted():
    menu, cands = menu_of(cardv()), counterfactual_candidates()
    r = reason_reply()["counterfactuals"]
    r[0]["changes"][3]["to"] = "everywhere"                 # c2 is the reverse world; the card allows only "smallest only"
    st = dr.decide_after_change_lists(cands, cf(), menu, facts(), r, {})
    assert st["c2"].startswith("distractor: the derived picture does not match"), st


def test_a_derived_picture_that_still_shows_the_real_law_is_demoted():
    cv = cardv()
    menu, cands = menu_of(cv), counterfactual_candidates()
    menu["m2"]["predicted"] = [{"q": "q6", "allowed": ["among the largest stones only", "among the smallest stones only"]},
                               {"q": "q7", "allowed": ["yes", "no"]}]
    r = reason_reply()["counterfactuals"]
    r[0]["changes"][2]["to"] = "yes"                        # q7 kept
    r[0]["changes"][3]["to"] = "among the largest stones only"   # q6 kept: nothing breaks the real law
    st = dr.decide_after_change_lists(cands, cf(), menu, facts(), r, {})
    assert st["c2"] == "distractor: the derived picture still shows the real law", st


# ---------------------------------------------------------------- questions asked in picture sides (D43)


def sided_card():
    p = card_payload()
    p["questionnaire"].append({"id": "q9", "kind": "whole", "of": "", "question": "On which side of the beach are the ridges?",
                               "options": ["left", "right", "top", "bottom", "no ridges", "unclear"], "serves": "target",
                               "x_class": "", "sides": True})
    sides = {"m1": ["high-x side"], "m2": ["low-x side"], "m3": ["no ridges"], "m4": ["left", "right", "top", "bottom"]}
    for m in p["menu"]:
        m["predicted"].append({"q": "q9", "allowed": sides[m["id"]]})
    p["menu"][0]["look"].append({"q": "q9", "answers": ["high-x side"]})
    return p


def test_a_question_asked_in_picture_sides():
    p = sided_card()
    assert dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED) == []
    p["questionnaire"][-1]["options"] = ["left", "right", "no ridges", "unclear"]
    assert any("picture sides" in e for e in dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED))
    p = sided_card()
    p["questionnaire"][-1]["sides"] = False                  # the two phrases belong to sided questions only
    assert any("never \"unclear\"" in e for e in dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED))


def test_orient_turns_the_phrases_into_sides():
    rec = {"payload": sided_card()}
    rec["derived"] = dr.derive_card(rec["payload"])
    assert rec["derived"]["menu"]["m2"]["eligible"] is True   # judged on the phrases, before any original image
    cv = dr.card_for_design(rec)
    assert cv["sided_questions"] == ["q9"]
    o = dr.orient(cv, "right")
    real, rev = o["menu"][0], o["menu"][1]
    assert dr.allowed(real)["q9"] == {"right"} and dr.allowed(rev)["q9"] == {"left"}
    assert real["look"][-1]["answers"] == ["right"]
    assert dr.orient(cv, "") is cv


def test_the_design_names_the_high_side_when_the_card_asks_for_it():
    rec = {"payload": sided_card()}
    rec["derived"] = dr.derive_card(rec["payload"])
    cv = {**dr.card_for_design(rec), "_questionnaire": rec["payload"]["questionnaire"]}
    s = design()
    errs = dr.check_design(s, cv, facts(), ["camera"], "Pebbles", "Taken after a storm.")
    assert any("x.high_side must name" in e for e in errs), errs
    s["x"]["high_side"] = "right"
    assert dr.check_design(s, cv, facts(), ["camera"], "Pebbles", "Taken after a storm.") == []
    s2 = design()
    s2["x"]["high_side"] = "left"
    assert any("only for a card" in e for e in dr.check_design(s2, cardv(), facts(), ["camera"], "Pebbles", "Taken after a storm."))


def test_one_look_question_read_is_enough():
    cv = cardv()
    cv["menu"][0]["look"].append({"q": "q7", "answers": ["yes"]})
    f = facts()
    f["facts"][7]["answer"] = dr.UNCLEAR                    # q7 unread, q6 reads the look
    assert dr.real_check(cv, f) == ("", [], [])
    f["facts"][7]["answer"] = "no"                          # read otherwise: the original image does not show it
    assert dr.real_check(cv, f)[0] == "real-look-missing"


def test_a_switch_off_entry_writes_its_null_value():
    p = card_payload()
    p["menu"][2]["null"] = ""
    assert any("null value" in e for e in dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED))
    p = card_payload()
    p["menu"][1]["null"] = "none"
    assert any("null value" in e for e in dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED))


def test_the_null_phrase_is_short():
    p = card_payload()
    p["menu"][2]["null"] = "the same as that of the surrounding air"      # eight words
    assert dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED) == []
    p["menu"][2]["null"] = "exactly the same as that of the surrounding still air"
    assert any("at most" in e for e in dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED))


def test_a_question_that_disagrees_is_set_aside():
    cv = cardv()
    cv["menu"][0]["look"].append({"q": "q7", "answers": ["yes"]})
    f = facts()
    f["facts"][6]["answer"] = "everywhere"                  # q6 reads outside the real form
    death, notes, aside = dr.real_check(cv, f)
    assert (death, aside) == ("", ["q6"]) and notes[0].startswith("set aside")
    assert [x["q"] for x in dr.without_questions(f, aside)["facts"]].count("q6") == 0


# Everything in the picture that depends on the law under test is judged with the target: the paired
# manifestations (questions that serve paired) are predicted, compared and kept in every change list; whether a
# form looks unlike reality, and so may be drawn, is still decided on the target alone.

PAIRED_Q = {"id": "q9", "kind": "whole", "of": "", "question": "Is there a second, lower ridge on the beach?",
            "options": ["yes", "no", "there is no lower ridge", "unclear"], "serves": "paired", "x_class": ""}


def card_with_paired():
    p = card_payload()
    p["questionnaire"].append(dict(PAIRED_Q))
    for m, al in zip(p["menu"], (["yes", "there is no lower ridge"], ["no", "there is no lower ridge"],
                                 ["no", "there is no lower ridge"], ["yes", "there is no lower ridge"])):
        m["predicted"].append({"q": "q9", "allowed": al})
    return p


def cardv_of(p):
    rec = {"payload": p, "derived": dr.derive_card(p)}
    return {**dr.card_for_design(rec), "_questionnaire": p["questionnaire"]}


def facts_with_paired(answer="yes"):
    fx = facts()
    fx["facts"].append({"id": "q9", "q": "q9", "kind": "whole", "serves": "paired", "question": "", "answer": answer})
    return fx


def test_card_predicts_every_paired_question():
    assert dr.check_phenomenon(card_with_paired(), "the size of pebbles", PAGE, BANNED) == []
    p = card_with_paired()
    p["menu"][1]["predicted"].pop()                     # no answers for the paired question
    errs = dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED)
    assert any("serves target or paired" in e for e in errs), errs


def test_two_entries_differing_only_on_a_paired_question_are_one():
    p = card_with_paired()
    p["menu"][3]["predicted"][0]["allowed"] = ["nowhere"]    # the flattening now reads as the switch-off on the target
    p["menu"][3]["predicted"][1]["allowed"] = ["no"]
    p["menu"][3]["predicted"][2]["allowed"] = ["yes"]        # and differs from it only on the paired question
    errs = dr.check_phenomenon(p, "the size of pebbles", PAGE, BANNED)
    assert any("identical answers on the target questions" in e for e in errs), errs


def test_a_form_unlike_reality_only_on_a_paired_question_is_neither_eligible_nor_drawable():
    p = card_with_paired()
    real_target = [dict(e) for e in p["menu"][0]["predicted"][:2]]
    p["menu"][1]["predicted"][:2] = real_target              # the reversal as the real form on the target...
    p["menu"][1]["predicted"][2]["allowed"] = ["no"]         # ...unlike it only on the lower ridge
    d = dr.derive_card(p)
    assert not d["menu"]["m2"]["eligible"] and "allows every answer" in d["menu"]["m2"]["why"]
    cv = cardv_of(p)
    menu = {m["id"]: m for m in cv["menu"]}
    assert not dr.drawable(menu["m2"], cv, facts_with_paired())
    cv = cardv_of(card_with_paired())                        # the reversal unlike reality on the target: drawable
    assert dr.drawable({m["id"]: m for m in cv["menu"]}["m2"], cv, facts_with_paired())


def test_a_paired_manifestation_left_as_in_reality_is_caught():
    cv = cardv_of(card_with_paired())
    menu = {m["id"]: m for m in cv["menu"]}
    fx = facts_with_paired("yes")
    assert dr.explains(menu["m1"], fx)                       # the real image, its lower ridge as reality allows
    reversed_target = {"q6": "among the smallest stones only", "q7": "no"}
    assert not dr.explains(menu["m2"], fx, reversed_target)  # the target reversed, the lower ridge left as it was
    assert dr.explains(menu["m2"], fx, {**reversed_target, "q9": "no"})
    # the real check judges the paired question too: an original image reading it outside the real form sets it aside
    death, _, aside = dr.real_check(cv, facts_with_paired("no"))
    assert death == "" and aside == ["q9"]


def test_every_paired_fact_gets_an_entry_listed_or_not():
    cv, fx = cardv_of(card_with_paired()), facts_with_paired("yes")
    assert "q9" not in (design()["editing"].get("paired") or [])         # the design does not list it
    errs = dr.check_change_lists(reason_reply(), cf(), cv, fx, design(), ["more"])
    assert any("need an entry, changed or kept" in e and "q9" in e for e in errs), errs
    r = reason_reply()
    for c in r["counterfactuals"]:
        c["changes"].append({"fact": "q9", "to": "no", "appearance": "No ridge lies lower down the beach.", "like": ""})
    assert dr.check_change_lists(r, cf(), cv, fx, design(), ["more"]) == []


# A card written before paired manifestations were judged gets the predicted answers of its paired questions from the
# card's own model, and nothing else of it changes.


