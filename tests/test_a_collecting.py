import json
from pathlib import Path

import pytest
from test_a_fakes import FakeWiki

from cosmos import config, csvio
from construction.a_collection import collecting

PROMPTS = Path(__file__).parents[1] / "prompts" / "construction" / "a_collection"


def test_grid_loads_from_the_prompt_file():
    cells = collecting.load_cells(PROMPTS)
    ids = [c for c, _ in cells]
    assert len(ids) == len(set(ids)) == 60
    assert all(text.startswith(("Discipline: ", "Everyday setting: ")) for _, text in cells)
    for discipline in config.DISCIPLINES:
        assert sum(text.startswith(f"Discipline: {discipline}.") for _, text in cells) == 8


def test_clean_title():
    assert collecting.clean_title("  Sun_dog#History ") == "Sun dog"
    assert collecting.clean_title("Corona   (optical phenomenon)") == "Corona (optical phenomenon)"
    assert collecting.clean_title("a|b") == ""
    assert collecting.clean_title("   ") == ""


def test_validate_payload_rejects_bad_entries():
    with pytest.raises(collecting.MechanicalFailure):
        collecting.validate_payload({"phenomena": [{"name": "x", "wikipedia_title": " ", "discipline": "physics"}]})
    with pytest.raises(collecting.MechanicalFailure):
        collecting.validate_payload({"phenomena": [{"name": "x", "wikipedia_title": "X", "discipline": "other"}]})
    collecting.validate_payload({"phenomena": []})


def _wiki():
    return FakeWiki(
        meta={
            "Rainbow": {"missing": False, "qid": "Q1052", "disambiguation": False},
            "Sun dog": {"missing": False, "qid": "Q207500", "disambiguation": False},
            "Halo (optical phenomenon)": {"missing": False, "qid": "Q3234", "disambiguation": False},
            "Corona": {"missing": False, "qid": "Q999", "disambiguation": True},
            "Dew": {"missing": False, "qid": "", "disambiguation": False},
            "Moonbow of Doom": {"missing": True, "qid": "", "disambiguation": False},
        },
        redirects={"Sundog": "Sun dog", "Parhelion": "Sun dog"},
    )


def _entry(name, title, discipline="physics"):
    return {"name": name, "wikipedia_title": title, "discipline": discipline}


class _FakeModel:
    """Scripted answers per (cell, round); records the do-not-repeat blocks."""

    def __init__(self, script):
        self.script = script
        self.seen_blocks = []

    def __call__(self, calls_dir, step, prompt, model, user, schema, validate, phen_id, **kw):
        self.seen_blocks.append(user)
        payload = {"phenomena": self.script[phen_id]}
        validate(payload)
        return payload, {"response_id": f"r-{phen_id}", "round": 1}


def _two_cell_prompts(tmp_path):
    """The real prompt file with the grid cut to two cells."""
    src = (PROMPTS / "01-enumeration.md").read_text(encoding="utf-8")
    head, _, tail = src.partition("## Cells")
    body = tail.split("```")[0]
    grid = "\n```\nphy-sky-optics | Discipline: physics. Area: atmospheric and sky optics.\nset-garden | Everyday setting: garden and backyard (any of the five disciplines).\n```\n"
    dst = tmp_path / "prompts" / "01-enumeration.md"
    dst.parent.mkdir(parents=True)
    dst.write_text(head + "## Cells" + body + grid, encoding="utf-8")
    return tmp_path / "prompts"


def test_run_and_finalize(tmp_path, monkeypatch):
    monkeypatch.setattr(collecting, "STOP_NEW", 3)
    monkeypatch.setattr(collecting, "MAX_ROUNDS", 3)
    prompts = _two_cell_prompts(tmp_path)
    model = _FakeModel(
        {
            # round 1: three new pages, one redirect duplicate, one red link -> stays open
            "phy-sky-optics#1": [
                _entry("Rainbow", "Rainbow"),
                _entry("Sun dog", "Sundog"),
                _entry("Parhelion", "Parhelion"),
                _entry("Halo", "Halo_(optical phenomenon)"),
                _entry("Moonbow of doom", "Moonbow of Doom"),
            ],
            # round 2: only repeats and a disambiguation page -> closes
            "phy-sky-optics#2": [_entry("Rainbow", "Rainbow"), _entry("Corona", "Corona")],
            # garden: two new pages (new is counted per cell) -> below the stop threshold, closes at once
            "set-garden#1": [_entry("Dew", "Dew", "earth science"), _entry("Rainbow", "Rainbow", "earth science")],
        }
    )
    monkeypatch.setattr(collecting, "judged_call", model)

    result = collecting.run(tmp_path, _wiki(), prompts, workers=1)
    assert result == {"cells_run": 2, "calls": 3, "cells_closed": 2, "cells_total": 2}
    # The second round saw the first round's proposals as a do-not-repeat list.
    assert "- Sundog" in model.seen_blocks[1] and "- Sun dog" in model.seen_blocks[1]
    assert "(none yet)" in model.seen_blocks[0]

    rounds = collecting.read_rounds(tmp_path)
    assert [e["round"] for e in rounds["phy-sky-optics"]] == [1, 2]
    assert rounds["phy-sky-optics"][1]["call_round"] == 1

    # Resumable: nothing left to do, no new calls.
    again = collecting.run(tmp_path, _wiki(), prompts, workers=1)
    assert again["calls"] == 0

    final = collecting.finalize(tmp_path, prompts)
    layer = config.layer_dir(tmp_path, "01-collecting")
    admitted = csvio.read_csv(layer / "admitted-all.csv")
    assert [r["title"] for r in admitted] == ["Dew", "Halo (optical phenomenon)", "Rainbow", "Sun dog"]
    assert [r["phen_id"] for r in admitted] == ["phen-00001", "phen-00002", "phen-00003", "phen-00004"]
    rainbow = next(r for r in admitted if r["title"] == "Rainbow")
    assert rainbow["cells"] == "phy-sky-optics;set-garden"
    # Two physics votes against one earth-science vote.
    assert rainbow["domain_hint"] == "physics"
    sundog = next(r for r in admitted if r["title"] == "Sun dog")
    assert sundog["proposed_names"] == "Sun dog;Parhelion"

    summary = json.loads((layer / "summary.json").read_text(encoding="utf-8"))
    assert summary["discarded"] == {"disambiguation": 1, "missing-page": 1}
    assert summary["input"] == summary["admitted"] + sum(summary["discarded"].values())
    assert summary["cells"]["phy-sky-optics"]["new_resolved_per_round"] == [3, 0]
    assert final == {"admitted": 4, "discarded": {"missing-page": 1, "disambiguation": 1}}
    kills = csvio.read_csv(layer / "discarded-disambiguation.csv")
    assert kills[0]["title"] == "Corona" and kills[0]["phen_id"] == ""


def test_finalize_refuses_an_open_grid(tmp_path):
    prompts = _two_cell_prompts(tmp_path)
    with pytest.raises(RuntimeError, match="not closed"):
        collecting.finalize(tmp_path, prompts)
