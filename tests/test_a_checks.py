import json

from test_a_fakes import FakeWiki

from construction.a_collection import checks
from cosmos import config, csvio
from cosmos.canonical import canonical
from construction.a_collection import collecting, domain_filtering, law_pairing

PAGE = canonical("The glow's brightness depends on the concentration of the reagent.")


def _base_row(i, **extra):
    row = {
        "phen_id": f"phen-{i:05d}",
        "title": f"Phen {i}",
        "qid": f"Q{i}",
        "url": f"https://en.wikipedia.org/wiki/Phen_{i}",
        "cells": "phy-sky-optics",
        "domain_hint": "",
        "proposed_names": "An effect.",
    }
    row.update(extra)
    return row


def _build_workspace(ws):
    csvio.freeze_layer(
        config.layer_dir(ws, "01-collecting"),
        collecting.COLUMNS,
        [_base_row(1), _base_row(2)],
        {"list-page": [_base_row(3)]},
    )
    csvio.freeze_layer(
        config.layer_dir(ws, "02-domain-filtering"),
        domain_filtering.ADMIT_COLUMNS,
        [_base_row(1, discipline="chemistry")],
        {
            **{cls: [] for cls in domain_filtering.KILL_CLASSES},
            "human-process": [_base_row(2, category="human-process", reason="a device")],
        },
        discard_columns=domain_filtering.DISCARD_COLUMNS,
    )
    csvio.freeze_layer(
        config.layer_dir(ws, "03-law-pairing"),
        law_pairing.ADMIT_COLUMNS,
        [_base_row(1, discipline="chemistry", variable="concentration of the reagent")],
        {"no-governing-variable": [], "check-failed": []},
        discard_columns=law_pairing.DISCARD_COLUMNS,
    )
    csvio.write_csv(
        ws / "data-filtering" / "pair.csv",
        config.PAIR_CSV_COLUMNS,
        [
            {
                "phen_id": "phen-00001",
                "phenomenon": "Phen 1",
                "discipline": "chemistry",
                "defining_feature": "a glow in the reaction vessel",
                "variable": "concentration of the reagent",
                "variable_quote": "The glow's brightness depends on the concentration of the reagent.",
                "source_url": "https://en.wikipedia.org/wiki/Phen_1",
            }
        ],
    )


def test_all_checks_pass_on_consistent_workspace(tmp_path):
    _build_workspace(tmp_path)
    client = FakeWiki(pages={"Phen 1": PAGE})
    results = dict(checks.run_all(tmp_path, client))
    assert all(problem is None for problem in results.values()), results


def test_funnel_detects_imbalance(tmp_path):
    _build_workspace(tmp_path)
    layer = config.layer_dir(tmp_path, "01-collecting")
    summary = json.loads((layer / "summary.json").read_text(encoding="utf-8"))
    summary["input"] += 1
    (layer / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    assert checks.check_funnel(tmp_path) is not None


def test_lineage_detects_foreign_id(tmp_path):
    _build_workspace(tmp_path)
    pair_path = tmp_path / "data-filtering" / "pair.csv"
    rows = csvio.read_csv(pair_path)
    rows[0]["phen_id"] = "phen-99999"
    csvio.write_csv(pair_path, config.PAIR_CSV_COLUMNS, rows)
    assert "pair.csv" in checks.check_id_lineage(tmp_path)


def test_quotes_verbatim_detects_drift(tmp_path):
    _build_workspace(tmp_path)
    client = FakeWiki(pages={"Phen 1": canonical("The page was rewritten entirely.")})
    assert checks.check_quotes_verbatim(tmp_path, client) is not None
