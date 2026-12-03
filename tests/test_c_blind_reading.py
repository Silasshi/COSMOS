"""The blind reading's classes and the doubts the VLM as judge is shown; which images are live."""
from cosmos.io import write_json
from construction.c_generation import blind_reading as br, judge, instruction as ins


def test_an_image_is_ok_only_when_its_own_candidate_alone_fits():
    assert br.classify("c2", {"c1": False, "c2": True, "c3": False}, [])[0] == "ok"
    assert br.classify("c2", {"c1": True, "c2": False}, [])[0] == "other"
    assert br.classify("c2", {"c1": False, "c2": False}, [])[0] == "none"
    assert br.classify("c2", {"c1": True, "c2": True}, ["q5"])[0] == "unverifiable"
    assert br.classify("c2", {"c1": True, "c2": True}, [])[0] == "other"


def test_the_judge_is_told_the_blind_doubts_only_when_there_are_some():
    assert judge.doubt_lines(None).startswith("None given")
    assert judge.doubt_lines({"class": "ok", "doubts": []}).startswith("None: the blind reading confirmed")
    row = {"class": "other", "why": "fits c1, not its own candidate",
           "doubts": [{"question": "How many arcs?", "allowed": ["two"], "answers": {"claude": "three", "gpt": "two"}}]}
    assert judge.doubt_lines(row) == "How many arcs? | two | reader 1: three; reader 2: two"
    assert judge.doubt_lines({"class": "none", "why": "no candidate fits it", "doubts": []}) == "The readers' facts no candidate fits it."


def test_a_reading_counts_only_for_the_image_it_read(tmp_path):
    img = {"cid": "c2", "is_real": False, "file": "02-editing/c2/1.png", "sha256": "aaa"}
    assert not br.read_current(tmp_path, "phen-1", img)
    write_json(judge.blind_dir(tmp_path, "phen-1") / "c2" / "facts.json", {"image": img, "facts": []})
    assert br.read_current(tmp_path, "phen-1", img)
    assert not br.read_current(tmp_path, "phen-1", {**img, "sha256": "bbb"})    # a redraw put in place


def test_live_images_are_the_accepted_ones_or_those_the_review_shows(tmp_path, monkeypatch):
    d = ins.run_dir(tmp_path, "phen-1")
    shown = [{"candidate_id": "c1", "is_real": True, "choices": [{"file": "02-editing/c1/1.png", "sha256": "s1"}]}]
    from construction.human_review import image_review
    monkeypatch.setattr(image_review, "shown", lambda ws, phen: shown)
    assert judge.live_images(tmp_path, "phen-1") == [{"cid": "c1", "is_real": True, "file": "02-editing/c1/1.png", "sha256": "s1"}]
    write_json(d / "03-review.json", {"variants": [
        {"candidate_id": "c1", "is_real": True, "state": "live", "image": {"file": "02-editing/c1/1.png", "sha256": "s1"}},
        {"candidate_id": "c2", "is_real": False, "state": "held", "image": {"file": "02-editing/c2/1.png", "sha256": "s2"}}]})
    assert [i["cid"] for i in judge.live_images(tmp_path, "phen-1")] == ["c1"]


def test_the_phenomena_are_the_assembled_ones_or_those_named(tmp_path):
    runs = tmp_path / "question-design" / "runs"
    write_json(runs / "phen-1" / "07-phenomenon.json", {"state": "assembled"})
    write_json(runs / "phen-2" / "07-phenomenon.json", {"state": "building"})
    assert judge.phenomena(tmp_path, []) == ["phen-1"]
    assert judge.phenomena(tmp_path, ["phen-2"]) == ["phen-2"]            # named explicitly
    assert judge.phenomena(tmp_path, ["phen-1", "phen-3"]) == ["phen-1", "phen-3"]
