"""The image review offline: the person's answers read into the review record, the author's decisions applied to it
(a stored settlement is reproduced byte for byte), the sheet, and the author's page data."""
import copy
import json
from pathlib import Path

import pytest
from PIL import Image

from construction.human_review import image_review as ir
from construction.human_review import key_review_page
from cosmos.io import read_json, sha256_file, write_json
from cosmos.paths import F_PHENOMENON, F_SCENE, Workspace

GOLDEN = Path(__file__).parent / "golden" / "review"
PHEN = "phen-90001"


def build(ws: Path, check_failed=()) -> Path:
    """Three drawn versions (the real one and two counterfactual) and the original image; `check_failed` ids have no
    image that passed the editing checks."""
    d = Workspace(ws).image_runs / PHEN
    variants = []
    for i, cid in enumerate(("c1", "c2", "c3")):
        f = d / "02-editing" / cid / "1.png"
        f.parent.mkdir(parents=True)
        Image.new("RGB", (32, 16), (40 * i, 80, 120)).save(f)
        variants.append({"candidate_id": cid, "is_real": cid == "c1", "images": [
            {"k": 1, "file": f"02-editing/{cid}/1.png", "sha256": sha256_file(f), "generation_id": f"g-{cid}", "served": "snap",
             "checks": ["x"] if cid in check_failed else []}]})
    Image.new("RGB", (32, 16), (255, 255, 255)).save(d / "working-base.png")
    write_json(d / "02-base.json", {"working_base": "working-base.png"})
    write_json(d / "02-editing.json", {"snapshot": "snap", "variants": variants})
    return ws


def test_a_stored_settlement_is_reproduced_byte_for_byte(tmp_path):
    cases = json.loads((GOLDEN / "settle.json").read_text(encoding="utf-8"))
    assert len(cases) == 3
    for case in cases:
        ws = tmp_path / case["phen_id"]
        events = Workspace(ws).events(case["phen_id"])
        events.parent.mkdir(parents=True)
        events.write_text("".join(json.dumps(e) + "\n" for e in case["events"]), encoding="utf-8")
        got = ir.settle(copy.deepcopy(case["unsettled"]), ir.author_holds(ws, case["phen_id"]), ir.author_lives(ws, case["phen_id"]))
        assert json.dumps(got, ensure_ascii=False, indent=1) == json.dumps(case["settled"], ensure_ascii=False, indent=1)


def test_the_latest_decision_on_a_version_counts(tmp_path):
    events = Workspace(tmp_path).events(PHEN)
    events.parent.mkdir(parents=True)
    rows = [{"event": ir.HELD, "candidate_id": "c2", "why": "a"}, {"event": ir.ACCEPTED, "candidate_id": "c2", "why": "b"},
            {"event": "something else", "candidate_id": "c3", "why": "c"}]
    events.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert ir.author_decisions(tmp_path, PHEN) == {"c2": ("live", "b")}
    assert ir.author_holds(tmp_path, PHEN) == {} and ir.author_lives(tmp_path, PHEN) == {"c2": "b"}


def test_only_images_that_passed_the_editing_checks_are_shown_and_numbered(tmp_path):
    build(tmp_path, check_failed=("c2",))
    assert [v["candidate_id"] for v in ir.shown(tmp_path, PHEN)] == ["c1", "c3"]
    assert [(v["v"], v["candidate_id"]) for v in ir.versions(tmp_path, PHEN)] == [(1, "c1"), (2, "c3")]


def test_answers_name_the_versions_that_do_not_work():
    variants = [{"v": 1}, {"v": 2}, {"v": 3}]
    assert ir.parse({"ticked": ["Version 2", 3, "All work", "Version 9"], "comment": " it is not drawn "}, variants) == ({2, 3}, "it is not drawn")
    assert ir.parse({}, variants) == (set(), "")


def test_pull_writes_the_review_record_and_reading_the_same_answers_again_changes_nothing(tmp_path):
    build(tmp_path)
    answers = {"ticked": ["Version 3"], "comment": "the second change is missing", "submitted": "2026-01-01T00:00:00Z"}
    rec = ir.pull(tmp_path, PHEN, answers, reviewer="reviewer-1")
    assert [(v["candidate_id"], v["verdict"], v["state"]) for v in rec["variants"]] == [
        ("c1", "works", "live"), ("c2", "works", "live"), ("c3", "fails", "held")]
    assert rec["scene"] == "accepted" and rec["held"] == ["c3"] and rec["comment"] == "the second change is missing"
    assert rec["variants"][0]["image"] == {"file": "02-editing/c1/1.png", "sha256": rec["variants"][0]["image"]["sha256"], "k": 1,
                                           "generation_id": "g-c1", "served": "snap"}
    f = Workspace(tmp_path).image_runs / PHEN / "03-review.json"
    before = f.read_bytes()
    assert ir.pull(tmp_path, PHEN, answers) == rec and f.read_bytes() == before
    assert not (f.parent / "attempts").exists()


def test_a_scene_without_a_real_or_a_counterfactual_version_is_held(tmp_path):
    build(tmp_path)
    assert ir.pull(tmp_path, PHEN, {"ticked": [1], "submitted": "t1"})["scene"] == "held"
    assert ir.pull(tmp_path, PHEN, {"ticked": [2, 3], "submitted": "t2"})["scene"] == "held"
    assert ir.pull(tmp_path, PHEN, {"ticked": [], "submitted": "t3"})["scene"] == "accepted"


def test_the_author_holds_and_accepts_a_version_against_the_answers(tmp_path):
    build(tmp_path)
    ir.pull(tmp_path, PHEN, {"ticked": ["Version 3"], "submitted": "t1"})
    ir.hold_version(tmp_path, PHEN, "c2", "the author", "its change is not drawn")
    rec = read_json(Workspace(tmp_path).image_runs / PHEN / "03-review.json")
    assert [v["state"] for v in rec["variants"]] == ["live", "held", "held"] and rec["variants"][1]["held_by_author"] == "its change is not drawn"
    ir.accept_version(tmp_path, PHEN, "c3", "the author", "the check found it drawn")
    rec = read_json(Workspace(tmp_path).image_runs / PHEN / "03-review.json")
    assert rec["variants"][2]["state"] == "live" and rec["variants"][2]["accepted_by_author"] == "the check found it drawn"
    assert rec["scene"] == "accepted" and rec["held"] == ["c2"]
    events = [json.loads(x) for x in Workspace(tmp_path).events(PHEN).read_text(encoding="utf-8").splitlines()]
    assert [(e["event"], e["candidate_id"], e["who"]) for e in events] == [(ir.HELD, "c2", "the author"), (ir.ACCEPTED, "c3", "the author")]
    ir.pull(tmp_path, PHEN, {"ticked": [], "submitted": "t2"})           # a later read applies the decisions again
    assert [v["state"] for v in read_json(Workspace(tmp_path).image_runs / PHEN / "03-review.json")["variants"]] == ["live", "held", "live"]


def test_accepting_a_version_needs_a_review_record(tmp_path):
    build(tmp_path)
    with pytest.raises(SystemExit, match="not read back"):
        ir.accept_version(tmp_path, PHEN, "c2", "the author", "why")


def test_the_author_accepts_the_whole_phenomenon_without_a_review(tmp_path):
    build(tmp_path)
    ir.hold_version(tmp_path, PHEN, "c3", "the author", "not drawn")
    rec = ir.accept_scene(tmp_path, PHEN, "the author", "every image passed the checks")
    assert rec["accepted_by_author"] == {"by": "the author", "why": "every image passed the checks"} and rec["submissions"] == 0
    assert [v["state"] for v in rec["variants"]] == ["live", "live", "held"] and rec["scene"] == "accepted"
    events = [json.loads(x) for x in Workspace(tmp_path).events(PHEN).read_text(encoding="utf-8").splitlines()]
    assert events[-1]["event"] == ir.SCENE_ACCEPTED
    with pytest.raises(SystemExit, match="read back already"):
        ir.accept_scene(tmp_path, PHEN, "the author", "again")


def test_the_sheet_holds_the_original_and_every_version_and_is_written_once(tmp_path):
    build(tmp_path)
    f = ir.review_sheet(tmp_path, PHEN)
    assert f.exists() and f.parent.name == "review-sheet"
    with Image.open(f) as im:
        assert im.width == ir.SHEET_WIDTH
    assert ir.review_sheet(tmp_path, PHEN) == f


# ---------------------------------------------------------------- the author's page


def test_the_page_reads_the_lettered_options_of_a_question():
    text = "Context:\n- A prism.\n\nQuestion: Which?\n\nOptions:\nA. Yes, it is consistent.\nB. No, it is inconsistent.\nC. Cannot determine.\n\nRespond in exactly this format."
    assert key_review_page.options(text) == {"A": "Yes, it is consistent.", "B": "No, it is inconsistent.", "C": "Cannot determine."}


def test_the_page_data_holds_each_version_its_gold_and_its_checks(tmp_path):
    build(tmp_path)
    ir.pull(tmp_path, PHEN, {"ticked": ["Version 3"], "comment": "no change visible", "submitted": "t1"})
    d = Workspace(tmp_path).image_runs / PHEN
    write_json(Workspace(tmp_path).run(PHEN) / F_SCENE, {"pair": {"phenomenon": "Prism", "discipline": "physics"}, "candidates": [
        {"id": "c1", "is_real": True, "subtype": "none", "form": "monotonic-decreasing"},
        {"id": "c2", "is_real": False, "subtype": "reverse", "form": "monotonic-increasing"},
        {"id": "c3", "is_real": False, "subtype": "flatten", "form": "constant"}]})
    write_json(d / "03-review-law.json", {"payload": {"en": "The law in one sentence."}})
    write_json(d / "03-causal-chain.json", {"payload": {"versions": [{"id": c, "en": f"line {c}"} for c in ("c1", "c2", "c3")]}})
    write_json(d / "04-blind" / "c2" / "judge.json", {"verdict": "drawn", "reason": "seen"})
    write_json(d / "04-blind" / "c2" / "solver.json", {"class": "inconsistent"})
    text = {q: f"Question {q}\n\nOptions:\nA. one\nB. two\nC. none\n\nRespond." for q in ("anomaly", "law", "form")}
    gold = {c: {"anomaly": "A", "law": "B", "form": "A", "live": True} for c in ("c1", "c2")}
    write_json(Workspace(tmp_path).question_runs / PHEN / F_PHENOMENON, {"state": "assembled", "phenomenon_name_id": "name", "text": text, "gold": gold,
                                                                      "items": [1, 2, 3, 4, 5, 6]})
    recs = key_review_page.build(tmp_path)
    (r,) = recs
    assert (r["phenomenon"], r["discipline"], r["law"], r["items"], r["batch"], r["reviewer_comment"]) == (
        "Prism", "physics", "The law in one sentence.", 6, 0, "no change visible")
    assert [(v["n"], v["id"], v["line"], v["state"], v["held_by"]) for v in r["versions"]] == [
        (1, "c1", "line c1", "live", ""), (2, "c2", "line c2", "live", ""), (3, "c3", "line c3", "held", "reviewer")]
    assert r["versions"][1]["check"] == {"verdict": "drawn", "reason": "seen", "blind": "inconsistent"}
    assert r["versions"][0]["gold"]["law"] == {"letter": "B", "option": "two"} and r["versions"][2]["gold"] is None
    out = key_review_page.out_dir(tmp_path)
    assert (out / "sheets" / f"{PHEN}.jpg").exists() and (out / "packs" / "pack-01.json").exists()
    assert json.loads((out / "phenomena.json").read_text(encoding="utf-8"))[0]["pack"] == "packs/pack-01.json"
