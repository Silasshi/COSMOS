import json
from pathlib import Path

import pytest

from test_a_fakes import FakeWiki

from cosmos import config, csvio
from cosmos.canonical import canonical
from construction.a_collection import domain_filtering, law_pairing
from construction.a_collection.common import MechanicalFailure, append_ledger, read_ledger
from construction.a_collection.runner import RunResult

PAGE = canonical(
    "A rainbow is a meteorological phenomenon that appears as a multicoloured circular arc. "
    "The amount by which light is refracted depends upon its wavelength, and hence its colour. "
    "It always appears opposite the Sun."
)
PROMPTS = Path(__file__).parents[1] / "prompts" / "construction" / "a_collection"


def _payload(**overrides):
    payload = {
        "verdict": "paired",
        "defining_feature": "a multicoloured circular arc",
        "variable": "wavelength",
        "variable_quote": (
            "The amount by which light is refracted depends upon its wavelength, and hence its colour."
        ),
        "justification": "The colour of the refracted light is set by its wavelength.",
        "other_candidates": ["droplet size"],
    }
    payload.update(overrides)
    return payload


def test_validate_payload():
    law_pairing.validate_payload(_payload())
    law_pairing.validate_payload(_payload(other_candidates=[]))
    law_pairing.validate_payload({"verdict": "no-governing-variable"})
    with pytest.raises(MechanicalFailure, match="empty field 'variable'"):
        law_pairing.validate_payload(_payload(variable=""))
    with pytest.raises(MechanicalFailure, match="empty field 'defining_feature'"):
        law_pairing.validate_payload(_payload(defining_feature=" "))
    with pytest.raises(MechanicalFailure, match="list of strings"):
        law_pairing.validate_payload(_payload(other_candidates="droplet size"))
    with pytest.raises(MechanicalFailure, match="must not carry"):
        law_pairing.validate_payload({"verdict": "no-governing-variable", "variable": "wavelength"})
    # A stray defining_feature on a no-variable verdict is tolerated, not re-asked.
    law_pairing.validate_payload(
        {"verdict": "no-governing-variable", "defining_feature": "a coloured arc", "other_candidates": []}
    )
    with pytest.raises(MechanicalFailure, match="unknown verdict"):
        law_pairing.validate_payload({"verdict": "paired-ish"})


def test_check_good_pair_is_canonicalized():
    pair, failures = law_pairing.check_pair(_payload(), PAGE)
    assert failures == []
    assert pair["variable"] == "wavelength" and pair["other_candidates"] == ["droplet size"]
    assert pair["variable_quote"] in PAGE


def test_check_fabricated_quote_dies():
    pair, failures = law_pairing.check_pair(
        _payload(variable_quote="Rainbows depend on the wavelength of light."), PAGE
    )
    assert pair is None and "exact substring" in failures[0]


def test_check_variable_must_be_inside_quote():
    pair, failures = law_pairing.check_pair(_payload(variable="droplet size"), PAGE)
    assert pair is None and "substring of variable_quote" in failures[0]


def test_check_tolerates_typographic_variants_via_canonical_form():
    # NBSP and a curly apostrophe in the copied sentence must not kill a
    # genuine quote: model input and check read the same canonical text.
    quote = _payload()["variable_quote"].replace(" ", " ", 1)
    pair, failures = law_pairing.check_pair(_payload(variable_quote=quote), PAGE)
    assert failures == [] and pair["variable_quote"] in PAGE


def _make_layer_02(ws):
    rows = [
        {
            "phen_id": "phen-00001",
            "title": "Rainbow",
            "qid": "Q1052",
            "url": "https://en.wikipedia.org/wiki/Rainbow",
            "cells": "phy-sky-optics",
            "domain_hint": "physics",
            "proposed_names": "Rainbow",
            "discipline": "physics",
        },
        {
            "phen_id": "phen-00002",
            "title": "Patina",
            "qid": "Q2",
            "url": "https://en.wikipedia.org/wiki/Patina",
            "cells": "chem-oxidation",
            "domain_hint": "chemistry",
            "proposed_names": "Patina",
            "discipline": "chemistry",
        },
    ]
    csvio.freeze_layer(
        config.layer_dir(ws, "02-domain-filtering"), domain_filtering.ADMIT_COLUMNS, rows, {}
    )
    return rows


class FakeModel:
    def __init__(self, payloads):
        self.queue = [json.dumps(p) for p in payloads]
        self.users: list[str] = []

    def __call__(self, system, user, model, json_schema=None):
        self.users.append(user)
        return RunResult(
            text=self.queue.pop(0),
            response_id=f"fake-{len(self.users)}",
            model_actual=model,
            usage={"input_tokens": 1, "output_tokens": 1},
        )


def test_run_retries_once_with_check_feedback_then_records(tmp_path, monkeypatch):
    _make_layer_02(tmp_path)
    fake = FakeModel(
        [
            _payload(variable_quote="Rainbows depend on the wavelength of light."),  # fails check
            _payload(),  # passes on the retry
            {"verdict": "no-governing-variable"},  # Patina
        ]
    )
    monkeypatch.setattr("construction.a_collection.common.run_model", fake)
    client = FakeWiki(pages={"Rainbow": PAGE, "Patina": canonical("Patina is a thin layer.")})
    summary = law_pairing.run(tmp_path, client, PROMPTS)
    assert summary == {"judged": 2, "remaining": 0}
    # The retry carried the specific check error; the page text is what the
    # model quotes from and downstream words never appear in the prompt.
    assert "exact substring" in fake.users[1]
    assert "original_image" not in fake.users[0] and "modif" not in fake.users[0]
    ledger = read_ledger(config.layer_dir(tmp_path, "03-law-pairing") / "ledger.jsonl")
    rainbow = ledger["phen-00001"]
    assert rainbow["verdict"] == "paired" and rainbow["rounds"] == 2
    assert rainbow["variable"] == "wavelength" and rainbow["other_candidates"] == ["droplet size"]
    assert ledger["phen-00002"]["verdict"] == "no-governing-variable"


def test_run_second_check_failure_is_check_failed(tmp_path, monkeypatch):
    _make_layer_02(tmp_path)
    bad = _payload(variable_quote="Rainbows depend on the wavelength of light.")
    fake = FakeModel([bad, bad, {"verdict": "no-governing-variable"}])
    monkeypatch.setattr("construction.a_collection.common.run_model", fake)
    client = FakeWiki(pages={"Rainbow": PAGE, "Patina": "Patina is a thin layer."})
    law_pairing.run(tmp_path, client, PROMPTS)
    ledger = read_ledger(config.layer_dir(tmp_path, "03-law-pairing") / "ledger.jsonl")
    assert ledger["phen-00001"]["verdict"] == "check-failed"
    assert ledger["phen-00001"]["check_failures"]


def _ledger_entry(phen_id, verdict, **kw):
    entry = {
        "phen_id": phen_id,
        "verdict": verdict,
        "defining_feature": kw.get("defining_feature", ""),
        "variable": kw.get("variable", ""),
        "variable_quote": kw.get("variable_quote", ""),
        "justification": kw.get("justification", ""),
        "other_candidates": kw.get("other_candidates", []),
        "check_failures": kw.get("check_failures", []),
        "rounds": kw.get("rounds", 1),
        "prompt_version": "v3.0",
        "response_id": "sess",
        "round": 1,
    }
    return entry


def test_finalize_writes_one_row_per_phenomenon(tmp_path):
    _make_layer_02(tmp_path)
    ledger = config.layer_dir(tmp_path, "03-law-pairing") / "ledger.jsonl"
    checked, _ = law_pairing.check_pair(_payload(), PAGE)
    append_ledger(ledger, _ledger_entry("phen-00001", "paired", **checked))
    append_ledger(
        ledger,
        _ledger_entry(
            "phen-00002",
            "check-failed",
            check_failures=["variable_quote is not an exact substring of the page text"],
            rounds=2,
        ),
    )
    summary = law_pairing.finalize(tmp_path)
    assert summary == {
        "input": 2,
        "admitted": 1,
        "pair_rows": 1,
        "discarded": {"no-governing-variable": 0, "check-failed": 1},
    }

    pair_rows = csvio.read_csv(tmp_path / "data-filtering" / "pair.csv")
    assert list(pair_rows[0]) == list(config.PAIR_CSV_COLUMNS)
    assert pair_rows[0]["variable"] == "wavelength"
    assert pair_rows[0]["defining_feature"] == "a multicoloured circular arc"
    assert pair_rows[0]["variable_quote"] in PAGE
    assert pair_rows[0]["source_url"] == "https://en.wikipedia.org/wiki/Rainbow"
    # other_candidates stay in the ledger only: the table carries one
    # variable per phenomenon.
    assert "other_candidates" not in pair_rows[0]

    layer = config.layer_dir(tmp_path, "03-law-pairing")
    admitted = csvio.read_csv(layer / "admitted-all.csv")
    assert admitted[0]["variable"] == "wavelength"
    check_failed = csvio.read_csv(layer / "discarded-check-failed.csv")
    assert "exact substring" in check_failed[0]["reason"]


def test_finalize_one_to_one_check(tmp_path):
    _make_layer_02(tmp_path)
    ledger = config.layer_dir(tmp_path, "03-law-pairing") / "ledger.jsonl"
    append_ledger(ledger, _ledger_entry("phen-00001", "no-governing-variable"))
    with pytest.raises(RuntimeError, match="1:1"):
        law_pairing.finalize(tmp_path)
