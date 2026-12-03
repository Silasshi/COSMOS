import pytest

from cosmos import config, csvio
from construction.a_collection import collecting
from construction.a_collection.spotcheck import server


def _build_layer(ws, kills=30):
    rows = [
        {
            "phen_id": f"phen-{i:05d}",
            "title": f"Phen {i}",
            "qid": f"Q{i}",
            "url": "",
            "cells": "phy-sky-optics",
            "domain_hint": "",
            "proposed_names": "x",
        }
        for i in range(1, kills + 1)
    ]
    csvio.freeze_layer(
        config.layer_dir(ws, "01-collecting"), collecting.COLUMNS, [], {"list-page": rows, "year-page": rows[:3]}
    )


def test_sampling_is_deterministic_and_capped(tmp_path):
    _build_layer(tmp_path)
    q1 = server.build_queue(tmp_path, "01-collecting")
    q2 = server.build_queue(tmp_path, "01-collecting")
    assert [i["id"] for i in q1] == [i["id"] for i in q2]
    by_class = {}
    for item in q1:
        by_class.setdefault(item["class"], []).append(item)
    # Large class sampled down to the cap; small class taken whole.
    assert len(by_class["list-page"]) == config.SPOTCHECK_SAMPLE_SIZE
    assert len(by_class["year-page"]) == 3


def test_receipts_are_write_once(tmp_path):
    _build_layer(tmp_path)
    server.write_receipt(tmp_path, "01-collecting", "list-page", "phen-00001", "confirm", "")
    with pytest.raises(RuntimeError, match="write-once"):
        server.write_receipt(tmp_path, "01-collecting", "list-page", "phen-00001", "overturn", "no")


def test_overturn_lands_in_corrections(tmp_path):
    _build_layer(tmp_path)
    server.write_receipt(tmp_path, "01-collecting", "list-page", "phen-00002", "overturn", "real phenomenon")
    corrections = (config.receipts_dir(tmp_path) / "corrections.csv").read_text(encoding="utf-8")
    assert "phen-00002" in corrections and "real phenomenon" in corrections
