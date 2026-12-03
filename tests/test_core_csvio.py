import json

import pytest

from cosmos import csvio

COLS = ("phen_id", "title")


def rows(*pairs):
    return [{"phen_id": p, "title": t} for p, t in pairs]


def test_freeze_layer_four_files_including_zero_kill_class(tmp_path):
    csvio.freeze_layer(
        tmp_path,
        COLS,
        rows(("phen-00001", "Rainbow")),
        {"list-page": rows(("", "List of effects")), "year-page": []},
    )
    assert (tmp_path / "admitted-all.csv").exists()
    assert (tmp_path / "discarded-list-page.csv").exists()
    assert (tmp_path / "discarded-year-page.csv").exists()
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary == {
        "input": 2,
        "admitted": 1,
        "discarded": {"list-page": 1, "year-page": 0},
    }


def test_lf_only_bytes(tmp_path):
    csvio.freeze_layer(tmp_path, COLS, rows(("phen-00001", "Rainbow")), {})
    assert b"\r" not in (tmp_path / "admitted-all.csv").read_bytes()


def test_check_frozen_detects_tamper(tmp_path):
    csvio.freeze_layer(tmp_path, COLS, rows(("phen-00001", "Rainbow")), {})
    csvio.check_frozen(tmp_path)
    admitted = tmp_path / "admitted-all.csv"
    admitted.write_text(admitted.read_text(encoding="utf-8") + "phen-00002,Sneaky\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="fingerprint"):
        csvio.check_frozen(tmp_path)


def test_discard_columns_can_differ(tmp_path):
    csvio.freeze_layer(
        tmp_path,
        COLS,
        rows(("phen-00001", "Rainbow")),
        {"off-domain": [{"phen_id": "phen-00002", "title": "X", "reason": "a person"}]},
        discard_columns=COLS + ("reason",),
    )
    discarded = csvio.read_csv(tmp_path / "discarded-off-domain.csv")
    assert discarded[0]["reason"] == "a person"
