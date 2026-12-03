import pytest

from cosmos import config, csvio
from construction.a_collection import collecting, domain_filtering
from construction.a_collection.common import MechanicalFailure, append_ledger


def test_validate_payload():
    domain_filtering.validate_payload({"verdict": "admit", "discipline": "physics"})
    domain_filtering.validate_payload(
        {"verdict": "off-domain", "category": "not-a-phenomenon", "reason": "a person"}
    )
    with pytest.raises(MechanicalFailure, match="discipline"):
        domain_filtering.validate_payload({"verdict": "admit"})
    with pytest.raises(MechanicalFailure, match="discipline"):
        domain_filtering.validate_payload({"verdict": "admit", "discipline": "other"})
    with pytest.raises(MechanicalFailure, match="category"):
        domain_filtering.validate_payload({"verdict": "off-domain", "reason": "a device"})
    with pytest.raises(MechanicalFailure, match="category"):
        domain_filtering.validate_payload(
            {"verdict": "off-domain", "category": "off-domain", "reason": "a device"}
        )
    with pytest.raises(MechanicalFailure, match="empty reason"):
        domain_filtering.validate_payload(
            {"verdict": "off-domain", "category": "human-process", "reason": "  "}
        )
    with pytest.raises(MechanicalFailure, match="verdict"):
        domain_filtering.validate_payload({"verdict": "maybe"})
    # A stray other-verdict field is tolerated (models attach it
    # systematically on borderline pages and the API schema cannot forbid
    # it conditionally), but it is detected for the ledger.
    stray_admit = {"verdict": "admit", "discipline": "physics", "reason": "looks good"}
    stray_off = {
        "verdict": "off-domain",
        "category": "not-observable",
        "reason": "a scale",
        "discipline": "physics",
    }
    domain_filtering.validate_payload(stray_admit)
    domain_filtering.validate_payload(stray_off)
    assert domain_filtering.stray_field(stray_admit)
    assert domain_filtering.stray_field(stray_off)
    assert not domain_filtering.stray_field({"verdict": "admit", "discipline": "physics"})
    assert not domain_filtering.stray_field(
        {"verdict": "off-domain", "category": "not-observable", "reason": "a scale"}
    )


def test_kill_classes_are_the_closed_category_set():
    assert set(domain_filtering.SCHEMA["properties"]["category"]["enum"]) == set(
        domain_filtering.KILL_CLASSES
    )
    assert len(domain_filtering.KILL_CLASSES) == 5


def _make_layer_01(ws, n=2):
    rows = [
        {
            "phen_id": f"phen-{i:05d}",
            "title": f"Phen {i}",
            "qid": f"Q{i}",
            "url": f"https://en.wikipedia.org/wiki/Phen_{i}",
            "cells": "phy-sky-optics",
            "domain_hint": "",
            "proposed_names": "An effect.",
        }
        for i in range(1, n + 1)
    ]
    csvio.freeze_layer(config.layer_dir(ws, "01-collecting"), collecting.COLUMNS, rows, {})
    return rows


def _ledger_entry(phen_id, verdict, **kw):
    return {
        "phen_id": phen_id,
        "verdict": verdict,
        "discipline": kw.get("discipline", ""),
        "category": kw.get("category", ""),
        "reason": kw.get("reason", ""),
        "prompt_version": "v3.1",
        "response_id": "sess",
        "round": 1,
    }


def test_provisional_admitted_joins_partial_ledger(tmp_path):
    _make_layer_01(tmp_path, n=3)  # phen-00003 deliberately unjudged
    ledger = config.layer_dir(tmp_path, "02-domain-filtering") / "ledger.jsonl"
    append_ledger(ledger, _ledger_entry("phen-00001", "admit", discipline="physics"))
    append_ledger(
        ledger,
        _ledger_entry("phen-00002", "off-domain", category="human-process", reason="a device"),
    )
    rows = domain_filtering.provisional_admitted(tmp_path)
    assert [(r["phen_id"], r["discipline"]) for r in rows] == [("phen-00001", "physics")]


def test_provisional_admitted_rejects_mixed_versions(tmp_path):
    _make_layer_01(tmp_path)
    ledger = config.layer_dir(tmp_path, "02-domain-filtering") / "ledger.jsonl"
    append_ledger(ledger, _ledger_entry("phen-00001", "admit", discipline="physics"))
    stale = _ledger_entry("phen-00002", "admit", discipline="biology")
    stale["prompt_version"] = "v3.0"
    append_ledger(ledger, stale)
    with pytest.raises(RuntimeError, match="mixes prompt versions"):
        domain_filtering.provisional_admitted(tmp_path)


def test_finalize_requires_one_to_one_alignment(tmp_path):
    _make_layer_01(tmp_path)
    ledger = config.layer_dir(tmp_path, "02-domain-filtering") / "ledger.jsonl"
    append_ledger(ledger, _ledger_entry("phen-00001", "admit", discipline="physics"))
    with pytest.raises(RuntimeError, match="1:1"):
        domain_filtering.finalize(tmp_path)


def test_finalize_writes_one_discard_file_per_category(tmp_path):
    _make_layer_01(tmp_path, n=3)
    ledger = config.layer_dir(tmp_path, "02-domain-filtering") / "ledger.jsonl"
    append_ledger(ledger, _ledger_entry("phen-00001", "admit", discipline="physics"))
    append_ledger(
        ledger,
        _ledger_entry("phen-00002", "off-domain", category="human-process", reason="a device"),
    )
    append_ledger(
        ledger,
        _ledger_entry("phen-00003", "off-domain", category="medical-condition", reason="a disease"),
    )
    summary = domain_filtering.finalize(tmp_path)
    assert summary == {
        "input": 3,
        "admitted": 1,
        "discarded": {
            "not-a-phenomenon": 0,
            "medical-condition": 1,
            "human-process": 1,
            "not-observable": 0,
            "off-discipline": 0,
        },
    }
    layer = config.layer_dir(tmp_path, "02-domain-filtering")
    admitted = csvio.read_csv(layer / "admitted-all.csv")
    assert admitted[0]["discipline"] == "physics"
    devices = csvio.read_csv(layer / "discarded-human-process.csv")
    assert devices[0]["reason"] == "a device" and devices[0]["category"] == "human-process"
    # Every category has its file, including the empty ones: the funnel
    # reports zero kills explicitly.
    for category in domain_filtering.KILL_CLASSES:
        assert (layer / f"discarded-{category}.csv").exists()
    csvio.check_frozen(layer)


def test_finalize_refuses_illegal_ledger_category(tmp_path):
    _make_layer_01(tmp_path, n=1)
    ledger = config.layer_dir(tmp_path, "02-domain-filtering") / "ledger.jsonl"
    append_ledger(ledger, _ledger_entry("phen-00001", "off-domain", category="off-domain", reason="x"))
    with pytest.raises(RuntimeError, match="illegal category"):
        domain_filtering.finalize(tmp_path)
