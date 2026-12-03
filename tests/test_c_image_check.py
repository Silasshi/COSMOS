"""The image check's records: which one counts for an image, and the author's acceptance."""
from cosmos.io import write_json
from construction.c_generation import image_check as ic


def test_a_record_counts_only_for_its_image_reader_and_without_check_errors(tmp_path):
    img = {"phen_id": "p", "cid": "c1", "sha256": "aaa"}
    rec = {"image": {"sha256": "aaa"}, "reader": ic.CHECKERS["opus"], "check_errors": [], "verdict": "drawn"}
    write_json(tmp_path / "p" / "c1-opus.json", rec)
    assert ic.done(tmp_path, img, "opus") == rec
    assert ic.done(tmp_path, {**img, "sha256": "bbb"}, "opus") is None
    assert ic.done(tmp_path, img, "sol") is None
    write_json(tmp_path / "p" / "c1-opus.json", {**rec, "check_errors": ["x"]})
    assert ic.done(tmp_path, img, "opus") is None
    write_json(tmp_path / "p" / "attempts" / "1" / "c1-opus.json", rec)          # the image redrawn since: its record moved there
    assert ic.done(tmp_path, img, "opus") == rec


def test_the_authors_acceptance_is_of_one_image_and_says_drawn(tmp_path):
    img = {"phen_id": "p", "cid": "c1", "sha256": "aaa"}
    write_json(tmp_path / "p" / "c1-author.json", {"image": {"sha256": "aaa"}, "verdict": "drawn"})
    assert ic.author_accepted(tmp_path, img)
    assert ic.author_accepted(tmp_path, {**img, "sha256": "bbb"}) is None
    write_json(tmp_path / "p" / "c1-author.json", {"image": {"sha256": "aaa"}, "verdict": "not-drawn"})
    assert ic.author_accepted(tmp_path, img) is None
