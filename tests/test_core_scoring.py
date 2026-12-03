import pytest

from cosmos import scoring
from cosmos.scoring import ABSTAIN, chance_closed_form, kind_of, letter_of, outcome, pair_metrics

ANOMALY = {"consistent": "A", "inconsistent": "B", "cannot-determine": "C"}


def reply(text, **kw):
    return {"output_text": text, **kw}


def test_letter_of_tolerates_wrappings_and_rejects_ambiguity():
    assert letter_of("reasoning <answer>b</answer>") == "B"
    assert letter_of("<answer>**C.**</answer>") == "C"
    assert letter_of("<answer>(A)</answer>") == "A"
    assert letter_of("<think><answer>A</answer></think><answer>B</answer>") == "B"
    assert letter_of("<answer>A</answer> <answer>B</answer>") is None
    assert letter_of("<answer>AB</answer>") is None
    assert letter_of("no tag") is None


def test_outcome_each_reply_class():
    assert outcome(None, ANOMALY, "A", "anomaly")["kind"] == "missing"
    assert outcome(reply("", error="timeout"), ANOMALY, "A", "anomaly")["kind"] == "failed"
    assert outcome(reply("<answer>A</answer>", stop_reason="max_tokens"), ANOMALY, "A", "anomaly")["kind"] == "failed"
    assert outcome(reply("", stop_reason="refusal"), ANOMALY, "A", "anomaly") == {"kind": "refusal", "letter": "", "key": "", "refusal": "api"}
    assert outcome(reply("I cannot help with that."), ANOMALY, "A", "anomaly")["refusal"] == "text"
    assert outcome(reply("It is hard to say."), ANOMALY, "A", "anomaly")["kind"] == "unparsed"
    assert outcome(reply("<answer>D</answer>"), ANOMALY, "A", "anomaly")["kind"] == "unparsed"      # not one of the options
    right = outcome(reply("<answer>A</answer>"), ANOMALY, "A", "anomaly")
    assert right == {"kind": "correct", "letter": "A", "key": "consistent"}
    assert outcome(reply("<answer>B</answer>"), ANOMALY, "A", "anomaly")["kind"] == "wrong"
    assert outcome(reply("<answer>C</answer>"), ANOMALY, "A", "anomaly") == {"kind": "abstain", "letter": "C", "key": "cannot-determine"}


def test_kind_of():
    assert kind_of("A", "A", "C") == "correct" and kind_of("C", "A", "C") == "abstain" and kind_of("B", "A", "C") == "wrong"


def fixture_phenomena():
    phenomena = [
        {"phen_id": "p1", "phenomenon_name_id": "f1", "real": "r1", "cfs": ["c1a", "c1b"]},
        {"phen_id": "p2", "phenomenon_name_id": "f2", "real": "r2", "cfs": ["c2"]},
        {"phen_id": "p3", "phenomenon_name_id": "f3", "real": "r3", "cfs": ["c3"]},
    ]
    kinds = {}
    for p, c in (("p1", "r1"), ("p1", "c1a"), ("p1", "c1b"), ("p2", "r2"), ("p2", "c2"), ("p3", "r3"), ("p3", "c3")):
        for q in scoring.QUESTIONS:
            kinds[(p, c, q)] = "correct"
    kinds[("p1", "c1b", "anomaly")] = "wrong"
    kinds[("p3", "r3", "anomaly")] = "abstain"
    del kinds[("p2", "c2", "law")]                  # missing
    kinds[("p3", "c3", "form")] = "failed"
    return phenomena, kinds


def test_pair_metrics_on_three_phenomena():
    phenomena, kinds = fixture_phenomena()
    m = pair_metrics(phenomena, kinds)
    anomaly, law, form = (m["questions"][q] for q in ("anomaly", "law", "form"))
    # Anomaly: four pairs, right on p1/c1a and p2/c2 (p3's real image abstained, p1/c1b is wrong).
    assert anomaly["paired"]["mean"] == 0.5 and anomaly["paired"]["n"] == 4 and anomaly["paired"]["phenomena"] == 3
    assert anomaly["real"]["mean"] == pytest.approx(2 / 3, abs=1e-4) and anomaly["real"]["n"] == 3
    assert anomaly["counterfactual"]["mean"] == 0.75 and anomaly["counterfactual"]["n"] == 4
    # Law: the pair of p2 has an unscored image, so three pairs count, all right.
    assert law["paired"]["n"] == 3 and law["paired"]["mean"] == 1.0
    assert law["counterfactual"]["n"] == 3
    # Form: p3's counterfactual image failed.
    assert form["paired"]["n"] == 3 and form["counterfactual"]["n"] == 3
    # Over the three questions only pairs with all six replies scored count: p1/c1a (right), p1/c1b (wrong).
    assert m["three"]["n"] == 2 and m["three"]["mean"] == 0.5
    assert "strata" not in m


def test_pair_metrics_strata():
    phenomena, kinds = fixture_phenomena()
    strata = {("p1", "c1a"): {"form": "peak"}, ("p1", "c1b"): {"form": "flat"}, ("p2", "c2"): {"form": "peak"},
              ("p3", "c3"): {"form": "flat"}}
    m = pair_metrics(phenomena, kinds, strata)
    assert m["strata"]["form"]["peak|anomaly"]["n"] == 2 and m["strata"]["form"]["peak|anomaly"]["mean"] == 1.0
    assert m["strata"]["form"]["flat|anomaly"]["mean"] == 0.0


def test_chance_closed_form():
    pairs = [{"phen_id": "p1", "cf_candidate": "a", "form_options": 3}, {"phen_id": "p1", "cf_candidate": "b", "form_options": 3}]
    out = chance_closed_form(pairs)
    assert out["anomaly.real"] == round(1 / 3, 4) and out["anomaly.paired"] == round(1 / 9, 4)
    assert out["law.counterfactual"] == 0.2 and out["form.paired"] == round(1 / 16, 4)
    assert out["form.paired.options=3"] == round(1 / 16, 4)
    assert out["three.paired"] == round(1 / (3 * 5 * 4) ** 2, 4)
    assert ABSTAIN["anomaly"] == "cannot-determine"


def test_boot_phenomena_is_reproducible():
    values = [("f1", 1.0), ("f1", 0.0), ("f2", 1.0), ("f3", 0.0)]
    a, b = scoring.boot_phenomena(values, reps=200), scoring.boot_phenomena(values, reps=200)
    assert a == b and a["mean"] == 0.5 and a["phenomena"] == 3
