"""The judges' checks and agreement, the multi-turn conversation, the model table and the command line, offline."""

import json
from pathlib import Path

import pytest

from evaluation import cli, models as M
from evaluation.judges import agreement, explanations as E, real_image_audit as A
from evaluation.settings import multi_turn

GOLDEN = Path(__file__).parent / "golden" / "eval"


def halo() -> dict:
    return json.loads((GOLDEN / "halo.json").read_text(encoding="utf-8"))


def test_the_nineteen_models_have_an_identifier_a_host_and_a_cap():
    assert len(M.MODELS) == 19 and all(m["cap"] == 32000 and m["identifier"] for m in M.MODELS.values())
    assert M.endpoint("claude-opus-5-5") == ("anthropic", "claude-opus-5-5")
    assert M.endpoint("claude-opus-5-5", "openrouter") == ("openrouter", "anthropic/claude-opus-5.5")
    assert M.effort_of("gemma-4-31b") == "" and M.effort_of("kimi-k3") == "high"
    with pytest.raises(SystemExit):
        M.endpoint("kimi-k3", "anthropic")


def test_the_correct_answer_judge_needs_quotes_copied_from_the_explanation():
    text = "The red band lies outside, as dispersion requires."
    check = E.check_correct(text)
    ok = {"evidence": "derived feature", "evidence_quote": "red band lies outside", "described": "as real",
          "described_quote": "lies outside", "variable": "none", "variable_quote": "", "restates": "no", "restates_quote": ""}
    assert check(ok) == []
    assert check({**ok, "evidence_quote": "invented"}) == ["evidence_quote must be copied from the explanation"]
    assert check({**ok, "evidence": "none", "described": "as real"}) == ['described must be "unspecified" when evidence is not "derived feature"']
    assert E.category(ok) == "derived feature, described as real"
    assert E.category({**ok, "described": "as shown"}) == "right reason"


def test_the_wrong_answer_judge_takes_one_of_seven_categories():
    check = E.check_wrong("Red lies on the inner edge, so water bends red more.")
    assert check({"category": "theory change", "quote": "water bends red more"}) == []
    assert check({"category": "theory change", "quote": ""}) == ["give the supporting quote"]
    assert check({"category": "other", "quote": ""}) == [f"category must be one of {list(E.CATEGORIES)}"]
    assert check({"category": "not mentioned", "quote": ""}) == []


def test_which_judge_an_answer_goes_to():
    pkg = halo()["package"]
    real = next(c for c, g in pkg["gold"].items() if g["anomaly"] == pkg["letters"]["anomaly"]["consistent"])
    cf = next(c for c, g in pkg["gold"].items() if c != real)
    L = pkg["letters"]["anomaly"]
    assert E.task_of(pkg, real, cf, "anomaly", L["inconsistent"]) == "correct"
    assert E.task_of(pkg, real, cf, "anomaly", L["consistent"]) == "wrong" and E.task_of(pkg, real, cf, "anomaly", L["cannot-determine"]) == "wrong"
    assert E.task_of(pkg, real, cf, "law", pkg["letters"]["law"]["d1"]) is None


def test_two_judges_agreement_is_raw_and_kappa():
    rec = lambda cat: {"check_errors": [], "payload": {"category": cat, "quote": ""}}  # noqa: E731
    a = {i: rec(c) for i, c in enumerate(["a", "a", "b", "b", "a", "b"])}
    b = {i: rec(c) for i, c in enumerate(["a", "a", "b", "a", "a", "b"])}
    b[6] = rec("a")
    out = agreement.agreement(a, b)["category"]
    assert out["n"] == 6 and out["raw"] == 0.833 and out["kappa"] == 0.667 and out["disagreements"] == {"a / b": 1}


def test_the_real_image_audit_checks_and_flags():
    check = A.check_item("The lamp is on all day.")
    assert check({"verdict": "consistent", "cause": "", "quote": "", "remedy": "", "reason": "fine"}) == []
    assert check({"verdict": "inconsistent", "cause": "context", "quote": "lamp is on", "remedy": "redo", "reason": "x"}) == []
    assert check({"verdict": "inconsistent", "cause": "context", "quote": "nothing", "remedy": "redo", "reason": "x"})
    assert A.check_explanation("It is odd.")({"code": "other", "quote": "", "reason": "vague"}) == []
    pkg = halo()["package"]
    assert A.alarm("anomaly", pkg["letters"]["anomaly"]["inconsistent"], pkg) and not A.alarm("law", pkg["letters"]["law"]["no-law"], pkg)
    k = A.kappa_of([("a", "a"), ("b", "b"), ("a", "b"), ("b", "b")])
    assert round(k[0], 3) == 0.5 and k[1:] == (3, 4)


def test_the_multi_turn_conversation_has_a_first_page_and_six_question_turns_in_the_pairs_order():
    g = halo()
    pkg, card, cf = g["package"], g["card"], g["candidate"]
    real = next(c for c, x in pkg["gold"].items() if x["anomaly"] == pkg["letters"]["anomaly"]["consistent"])
    turns = multi_turn.conversation(pkg, card, {"id": "p1", "phen_id": pkg["phen_id"], "candidate_id": cf, "first_image": "counterfactual"})
    assert [t["turn"] for t in turns] == list(range(1, 8)) and turns[0]["candidate_id"] == cf and turns[4]["candidate_id"] == real
    assert turns[0]["text"].startswith("Scene\n\n") and "Do you know this phenomenon?" in turns[0]["text"]
    assert turns[0]["text"].endswith(pkg["text"]["anomaly"][pkg["text"]["anomaly"].index("\n\nRespond in exactly this format"):])
    assert turns[1]["text"] == "Image 1, question 1 of 3\n\n" + pkg["text"]["anomaly"] and turns[3]["page"] == "Image 1, question 3 of 3"
    shown_real = multi_turn.conversation(pkg, card, {"id": "p", "phen_id": "x", "candidate_id": cf, "first_image": "counterfactual", "page1_image": "real"})
    assert shown_real[0]["candidate_id"] == real


def test_the_command_line_names_every_setting():
    assert set(cli.SETTINGS) == {"main", "oracle", "cueing", "where-to-look", "verdict", "knowledge-probe", "observation-probe",
                                 "no-image", "no-context", "multi-turn"}
    with pytest.raises(SystemExit):
        cli.main(["run", "--manifest", "m.json", "--model", "nope"])
