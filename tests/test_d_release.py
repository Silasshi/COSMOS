"""The release lists: assembled phenomena whose every image the image check calls drawn, each listed once.
The image check's records are read through three hooks of `release_lists`, replaced here by readers of the same
records as the check writes them."""
import hashlib
import json

import pytest

from construction.d_questions import common as c, release_lists as release
from cosmos import config
from cosmos.io import read_json, retire, sha256_file, write_json
from cosmos.paths import F_PHENOMENON, Workspace

CHECKERS = {"opus": "reader", "sol": "other-reader"}


def image_check(ws, phen, cid, verdict, sha, checker="opus", when="20261010T120000Z"):
    """The image check's record of one image, as the checker writes it."""
    write_json(release.checks_dir() / phen / f"{cid}-{checker}.json",
               {"phen_id": phen, "cid": cid, "checker": checker, "reader": CHECKERS[checker], "image": {"sha256": sha},
                "verdict": verdict, "reason": "seen", "check_errors": [], "checked": when})


@pytest.fixture(autouse=True)
def hooks(tmp_path, monkeypatch):
    evaluation = tmp_path / "evaluation"
    evaluation.mkdir()
    monkeypatch.setitem(config._locations, "evaluation", evaluation)

    def live(ws, phen):
        rv = read_json(c.image_runs_dir(ws) / phen / "03-review.json")
        return [{"cid": v["candidate_id"], "is_real": v["is_real"], "file": v["image"]["file"], "sha256": v["image"]["sha256"]}
                for v in rv["variants"] if v["state"] == "live"]

    def done(checks, img, checker):
        f = checks / img["phen_id"] / f"{img['cid']}-{checker}.json"
        r = read_json(f) if f.exists() else None
        return r if r and not r["check_errors"] and r["image"]["sha256"] == img["sha256"] and r["reader"] == CHECKERS[checker] else None

    def author(checks, img):
        f = checks / img["phen_id"] / f"{img['cid']}-author.json"
        r = read_json(f) if f.exists() else None
        return r if r and r["image"]["sha256"] == img["sha256"] and r["verdict"] == "drawn" else None
    monkeypatch.setattr(release, "live_images", live)
    monkeypatch.setattr(release, "check_done", done)
    monkeypatch.setattr(release, "author_accepted", author)


def phenomenon(ws, phen, verdicts, state="assembled"):
    rf = c.image_runs_dir(ws) / phen / "03-review.json"
    write_json(rf, {"variants": [
        {"candidate_id": f"c{i}", "is_real": i == 1, "state": "live", "image": {"file": f"c{i}.png", "sha256": f"s{i}"}}
        for i in range(1, len(verdicts) + 1)]})
    write_json(c.run_dir(ws, phen) / F_PHENOMENON, {"state": state, "phenomenon_name_id": f"name-{phen}",
                                                      "review": {"sha256": sha256_file(rf)}})
    for i, v in enumerate(verdicts, 1):
        if v:
            image_check(ws, phen, f"c{i}", v, f"s{i}", when=f"2026101{i}T120000Z")


def test_only_phenomena_whose_every_image_the_opus_check_calls_drawn_go_in_and_each_only_once(tmp_path):
    phenomenon(tmp_path, "phen-1", ["drawn", "drawn"])
    phenomenon(tmp_path, "phen-2", ["drawn", "partly-drawn"])
    phenomenon(tmp_path, "phen-3", ["drawn", "drawn"], state="mechanical-unresolved")
    phenomenon(tmp_path, "phen-4", ["drawn", "question"])              # only drawn passes
    phenomenon(tmp_path, "phen-5", ["drawn", ""])                      # the second image not checked yet
    phenomenon(tmp_path, "phen-6", ["drawn", "drawn"])
    image_check(tmp_path, "phen-6", "c2", "drawn", "s2-earlier")    # the check is of an earlier image
    phenomenon(tmp_path, "phen-7", ["drawn", "not-drawn"])
    image_check(tmp_path, "phen-7", "c2", "drawn", "s2", checker="sol")   # Sol's verdict does not decide
    phenomenon(tmp_path, "phen-8", ["drawn", "drawn"])
    rf = c.image_runs_dir(tmp_path) / "phen-8" / "03-review.json"
    write_json(rf, {**read_json(rf), "redrawn": True})       # the record changed after the package was built
    phenomenon(tmp_path, "phen-9", ["drawn", "drawn"])
    write_json(c.image_runs_dir(tmp_path) / "phen-9" / "04-blind" / "c2" / "solver.json", {"class": "other"})   # the blind reading takes no part
    write_json(c.image_runs_dir(tmp_path) / "phen-9" / "04-blind" / "c2" / "judge.json", {"verdict": "not-drawn", "image_sha256": "s2"})
    rec = release.build(tmp_path, 1)
    assert [r["phen_id"] for r in rec["phenomena"]] == ["phen-1", "phen-9"]
    r = rec["phenomena"][0]
    assert r["decided"] == "2026-10-12T12:00:00Z" and r["verdict"] == "ok"
    assert r["package_sha256"] == hashlib.sha256((c.run_dir(tmp_path, "phen-1") / F_PHENOMENON).read_bytes()).hexdigest()
    body = json.dumps(rec["phenomena"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    assert rec["sha256"] == hashlib.sha256(body).hexdigest()
    phenomenon(tmp_path, "phen-2", ["drawn", "drawn"])                 # redrawn and found drawn
    assert [r["phen_id"] for r in release.build(tmp_path, 2)["phenomena"]] == ["phen-2"]
    with pytest.raises(SystemExit):
        release.build(tmp_path, 2)                                  # never overwritten


def test_a_new_version_of_the_lists_names_each_changed_package_and_records_what_changed(tmp_path):
    def package(phen, img_sha, context):
        rf = c.image_runs_dir(tmp_path) / phen / "03-review.json"
        pkg = {"state": "assembled", "phenomenon_name_id": f"name-{phen}", "review": {"sha256": sha256_file(rf)},
               "letters": {"anomaly": {"consistent": "A", "inconsistent": "B"}},
               "gold": {"c1": {"anomaly": "A", "live": True}, "c2": {"anomaly": "B", "live": True}},
               "text": {"context": context, "anomaly": context + " anomaly", "law": "law", "form": "form"},
               "items": [{"candidate_id": c, "image": {"sha256": s}} for c, s in (("c1", "s1"), ("c2", img_sha))]}
        write_json(c.run_dir(tmp_path, phen) / F_PHENOMENON, pkg)

    for phen in ("phen-1", "phen-2"):
        phenomenon(tmp_path, phen, ["drawn", "drawn"])
        package(phen, "s2", "A lamp.")
    v1 = release.build(tmp_path, 1)
    rf = c.image_runs_dir(tmp_path) / "phen-2" / "03-review.json"
    rv = read_json(rf)
    rv["variants"][1].update(image={"file": "c2.png", "sha256": "s2-new"}, redrawn={"accepted_by": "the author", "at": "20261024T080000Z"})
    write_json(rf, rv)
    retire(c.run_dir(tmp_path, "phen-2"), F_PHENOMENON)                  # the questions built again: the earlier package kept
    package("phen-2", "s2-new", "A lamp, lit.")
    lines = release.version(tmp_path, 2, "the author", "the check did not call it drawn")
    v2 = read_json(release.out_dir(tmp_path) / "v2" / "batch-1.json")
    assert [r["phen_id"] for r in v2["phenomena"]] == ["phen-1", "phen-2"] and v2["phenomena"][0] == v1["phenomena"][0]
    new = v2["phenomena"][1]
    assert new["package_sha256"] == hashlib.sha256((c.run_dir(tmp_path, "phen-2") / F_PHENOMENON).read_bytes()).hexdigest()
    assert new["decided"] == "2026-10-24T08:00:00Z"
    body = json.dumps(v2["phenomena"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    assert v2["sha256"] == hashlib.sha256(body).hexdigest() and v2["batch"] == 1
    [ln] = lines
    assert (ln["phen_id"], ln["candidate_id"], ln["image"], ln["image_sha256_before"], ln["image_sha256_after"]) == (
        "phen-2", "c2", "counterfactual", "s2", "s2-new")
    assert ln["texts_changed"] == ["context", "anomaly"] and ln["package_sha256_before"] == v1["phenomena"][1]["package_sha256"]
    assert ln["package_sha256_after"] == new["package_sha256"] and ln["decided_by"] == "the author" and ln["manifest"] == "v2/batch-1.json"
    assert [json.loads(x) for x in (release.out_dir(tmp_path) / "changes.jsonl").read_text(encoding="utf-8").splitlines()] == lines
    assert read_json(release.out_dir(tmp_path) / "batch-1.json") == v1      # the first lists stay as they were
    with pytest.raises(SystemExit):
        release.version(tmp_path, 2, "the author", "again")                      # never overwritten
    with pytest.raises(SystemExit, match="needs the lists of version 3"):
        release.version(tmp_path, 4, "the author", "version 3 is only a reading of version 2's lists")
    lines4 = release.version(tmp_path, 4, "the author", "from version 2's lists", base=2)
    assert read_json(release.out_dir(tmp_path) / "v4" / "batch-1.json")["phenomena"] == v2["phenomena"] and lines4 == []
    assert not (release.out_dir(tmp_path) / "v3").exists()


def test_an_image_the_check_did_not_call_drawn_goes_in_when_the_author_accepted_it_over_the_check(tmp_path):
    phenomenon(tmp_path, "phen-1", ["drawn", "partly-drawn"])
    phenomenon(tmp_path, "phen-2", ["drawn", "partly-drawn"])
    checks = release.checks_dir()
    accept = lambda phen, sha: write_json(checks / phen / "c2-author.json", {"phen_id": phen, "cid": "c2", "image": {"sha256": sha},
                                                                                  "verdict": "drawn", "by": "the author", "at": "20261029T120000Z"})
    accept("phen-1", "s2")
    accept("phen-2", "s2-earlier")                                  # the author accepted an earlier image
    rec = release.build(tmp_path, 1)
    assert [r["phen_id"] for r in rec["phenomena"]] == ["phen-1"] and rec["phenomena"][0]["decided"] == "2026-10-29T12:00:00Z"


def test_a_new_version_may_add_one_list_of_the_phenomena_no_list_names_yet(tmp_path):
    phenomenon(tmp_path, "phen-1", ["drawn", "drawn"])
    v1 = release.build(tmp_path, 1)
    phenomenon(tmp_path, "phen-2", ["drawn", "drawn"])                   # rescued later
    phenomenon(tmp_path, "phen-3", ["drawn", "partly-drawn"])            # not ready
    lines = release.version(tmp_path, 2, "Claude", "phenomena rescued", add_batch=True)
    v2 = release.out_dir(tmp_path) / "v2"
    assert read_json(v2 / "batch-1.json")["phenomena"] == v1["phenomena"]
    added = read_json(v2 / "batch-2.json")
    assert added["batch"] == 2 and [r["phen_id"] for r in added["phenomena"]] == ["phen-2"]
    assert [(ln["phen_id"], ln["what"], ln["manifest"]) for ln in lines] == [("phen-2", "phenomenon added", "v2/batch-2.json")]
    assert not (release.out_dir(tmp_path) / "batch-2.json").exists()     # the first version's lists are untouched
    with pytest.raises(SystemExit):
        release.version(tmp_path, 3, "Claude", "nothing to add", add_batch=True)


def test_a_phenomenon_set_aside_stays_out_until_it_is_rescued(tmp_path):
    phenomenon(tmp_path, "phen-1", ["drawn", "drawn"])
    ev = Workspace(tmp_path).runs / "phen-1" / "events.jsonl"
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text(json.dumps({"event": "deferred"}) + "\n", encoding="utf-8")
    assert release.row(tmp_path, "phen-1") is None
    with ev.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"event": "deferred phenomenon rescued"}) + "\n")
    assert release.row(tmp_path, "phen-1")
    with ev.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"event": "deferred phenomenon given up for now"}) + "\n")
    assert release.row(tmp_path, "phen-1") is None
