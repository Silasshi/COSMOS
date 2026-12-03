"""The page for selecting the original image: what it shows, and how the pick reaches the run folder."""
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from construction.human_review import selection_page as sp
from cosmos.io import read_json, write_json
from cosmos.paths import D_PRE, D_SCREEN, F_CARD, F_EXP, F_CHANGE_LISTS, F_SCENE, F_DESIGN, REOPEN

GOLDEN = Path(__file__).parent / "golden"
PIDS = ["a" * 16, "b" * 16, "c" * 16]


def run_folder(tmp_path) -> Path:
    """A design run folder with three images that passed the pre-check, ranked 1 to 3, and the explanation cached."""
    d = tmp_path / "scene-design" / "runs" / "phen-03486"
    d.mkdir(parents=True)
    shutil.copy(GOLDEN / "review" / "phen-03486" / F_CARD, d / F_CARD)
    shutil.copy(GOLDEN / "review" / "phen-03486" / "05-explanation.json", d / "05-explanation.json")
    shutil.copy(GOLDEN / "d" / "phen-03486" / "scene-design" / "runs" / "phen-03486" / F_SCENE, d / F_SCENE)
    # the cached explanation is the card's: its hash is the card's
    rec = read_json(d / "05-explanation.json")
    import hashlib
    rec["card_sha256"] = hashlib.sha256((d / F_CARD).read_bytes()).hexdigest()
    write_json(d / "05-explanation.json", rec)
    write_json(d / "pair-row.json", {"phen_id": "phen-03486", "phenomenon": "Rainbow"})
    write_json(d / F_EXP, {"payload": {"rater_guide": {"what_it_is": "A coloured arc.", "does_not_count": "A drawing of an arc."}}})
    (d / "candidates").mkdir()
    rows, ranking = [], []
    for rank, pid in enumerate(PIDS, 1):
        Image.new("RGB", (40, 30), (rank * 50, 20, 20)).save(d / "candidates" / f"{pid}.jpg")
        full = pid * 4
        rows.append({"original_image_id": full, "local_file": f"{pid}.jpg"})
        ranking.append({"rank": rank, "original_image_id": full})
        write_json(d / D_SCREEN / f"{pid}.json", {"candidate": {"original_image_id": full, "local_file": f"{pid}.jpg"},
                                                  "payload": {"content": f"A rainbow, image {rank}."}})
        write_json(d / D_PRE / pid / F_DESIGN, {"payload": {"context": [{"text": f"Context one of {rank}."}, {"text": "Context two."}]}})
    (d / "candidates.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    write_json(d / "ranking.json", ranking)
    return d


@pytest.fixture()
def shown(monkeypatch):
    monkeypatch.setattr(sp, "shown_original_images", lambda d: list(PIDS))


def test_the_page_holds_the_guide_the_criteria_the_images_and_the_question(tmp_path, shown):
    d = run_folder(tmp_path)
    html = sp.page(d)
    assert "Rainbow: choose an image" in html and "A coloured arc." in html and "A drawing of an arc." in html
    assert html.index("What it is") < html.index("The law") < html.index("What the versions change") < html.index("These do not count")
    assert "How to pick" in html and "None of them" in html and html.count("data:image/jpeg;base64,") == 3
    assert "A rainbow, image 2." in html and "Context one of 3." in html
    assert 'name="pick" value="1"' in html and 'name="pick" value="0"' in html and "selection.json" in html


def test_an_image_whose_change_lists_failed_or_that_was_set_aside_is_not_shown(tmp_path, shown):
    d = run_folder(tmp_path)
    write_json(d / D_PRE / PIDS[0] / F_CHANGE_LISTS, {"verdict": "dead"})
    write_json(d / D_PRE / PIDS[1] / F_CHANGE_LISTS, {"verdict": "designable"})
    log = d.parents[1] / REOPEN
    log.write_text(json.dumps({"phen_id": d.name, "original_image": PIDS[2], "failure": "original-image-set-aside"}) + "\n"
                   + json.dumps({"phen_id": "other", "original_image": PIDS[1], "failure": "original-image-set-aside"}) + "\n", encoding="utf-8")
    assert [p["rank"] for p in sp.original_image_list(d)] == [2]


def test_the_pick_is_checked_against_the_images_shown_and_written_as_the_answers_file(tmp_path, shown):
    d = run_folder(tmp_path)
    with pytest.raises(SystemExit, match="not the rank"):
        sp.record_pick(d, {"pick": 7})
    out = sp.record_pick(d, {"pick": 2, "none_reason": "", "shown": [{"n": 2, "rank": 2}]}, reviewer="reviewer-1")
    stored = read_json(d / "selection.json")
    assert stored == out and stored["pick"] == 2 and stored["reviewer"] == "reviewer-1" and stored["phenomenon"] == "Rainbow"
    none = sp.record_pick(d, {"pick": 0, "none_reason": " no image shows both bands "})
    assert none["pick"] == 0 and none["none_reason"] == "no image shows both bands"


def test_the_page_is_written_as_one_file(tmp_path, shown):
    d = run_folder(tmp_path)
    out = sp.write_page(d, tmp_path / "out" / "selection.html")
    assert out.read_text(encoding="utf-8").startswith("<!doctype html>")
