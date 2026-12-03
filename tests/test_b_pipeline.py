"""The sequential driver of the deduction steps: its method rules (the pre-check runs until seven images pass,
at most seven images with an unsure mark are tried, the pool is topped up from 40 towards 120 candidates, an
image that fails mechanically is tried twice and set aside, an image whose change lists fail is not shown
again) and the order in which it takes the images of the stored rainbow phenomenon. No model calls."""

import json
import shutil
from pathlib import Path

import pytest

from construction.b_deduction import pipeline
from construction.b_deduction.common import CRITERIA, ORIGINAL_IMAGE_BATCH, PRECHECK_TARGET
from construction.b_deduction.selection import selectable_original_images, shown_original_images
from cosmos import config, csvio
from cosmos.paths import D_PRE, F_CARD, F_EXP, F_PRE, F_CHANGE_LISTS, F_DESIGN, REOPEN

RUN = Path(__file__).parent / "golden" / "b" / "rainbow"
PHEN = "phen-03486"


def _graded(pids_marks):
    """screened() entries: (16-character id, unsure marks), in ranking order."""
    scores = {0: (2, 2, 2), 1: (1, 2, 2), 2: (1, 1, 2)}
    return [{"original_image_id": p + "0" * 48, "counterfactual_terrain": {"holds": True},
             "criteria": dict(zip(CRITERIA, ({"score": s} for s in scores[m])))} for p, m in pids_marks]


def _screened(monkeypatch, pids):
    monkeypatch.setattr(pipeline, "screened", lambda d: [{"original_image_id": p + "0" * 48} for p in pids])


def test_a_stubborn_image_is_tried_twice_then_set_aside(monkeypatch, tmp_path):
    calls = []

    def fake(phen, d, pid):
        calls.append(pid)
        return ("error", "design mechanical-unresolved") if pid == "a" * 16 else ("pass", "")

    _screened(monkeypatch, ["a" * 16, "b" * 16])
    monkeypatch.setattr(pipeline, "precheck_image", fake)
    results = pipeline.precheck("X", tmp_path)
    assert calls == ["a" * 16, "a" * 16, "b" * 16]
    assert results["a" * 16]["state"] == "error" and results["a" * 16]["tries"] == pipeline.PRECHECK_TRIES
    assert results["b" * 16]["state"] == "pass"
    calls.clear()
    pipeline.precheck("X", tmp_path)                      # a later run does not try the set-aside image again
    assert calls == []


def test_an_error_from_an_earlier_run_gets_one_more_try(monkeypatch, tmp_path):
    (tmp_path / F_PRE).write_text(json.dumps({"a" * 16: {"state": "error", "detail": "design failed"}}), encoding="utf-8")
    calls = []
    _screened(monkeypatch, ["a" * 16])
    monkeypatch.setattr(pipeline, "precheck_image", lambda phen, d, pid, *_: calls.append(pid) or ("dead", "x-insufficient: ..."))
    assert pipeline.precheck("X", tmp_path)["a" * 16]["state"] == "dead"
    assert calls == ["a" * 16]


def _run_folder(tmp_path, n_candidates=40):
    d = tmp_path / "run"
    d.mkdir(parents=True, exist_ok=True)
    (d / F_CARD).write_text(json.dumps({"verdict": "designable"}), encoding="utf-8")
    (d / F_EXP).write_text("{}", encoding="utf-8")
    (d / "candidates.jsonl").write_text("".join(json.dumps({"original_image_id": f"{i:064d}"}) + "\n" for i in range(n_candidates)), encoding="utf-8")
    (d / "ranking.json").write_text(json.dumps([{}] * n_candidates), encoding="utf-8")
    return d


def _prepared(monkeypatch, tmp_path, pool, results):
    d = _run_folder(tmp_path)
    monkeypatch.setattr(config, "workspace", lambda: tmp_path)
    monkeypatch.setattr(pipeline, "out_dir", lambda ws, phen: d)
    monkeypatch.setattr(pipeline, "screened", lambda d: _graded(pool))
    monkeypatch.setattr(pipeline, "precheck", lambda phen, d, *_: results)
    steps = []
    monkeypatch.setattr(pipeline, "run_step", lambda phen, step, **options: steps.append((step, options)) or 0)
    return pipeline.prepare("X"), steps


def test_a_set_aside_image_does_not_stop_the_top_up(monkeypatch, tmp_path):
    pool = [("a" * 16, 0), ("b" * 16, 0)]
    results = {"a" * 16: {"state": "error", "tries": 2}, "b" * 16: {"state": "pass"}}
    (state, detail), steps = _prepared(monkeypatch, tmp_path, pool, results)
    assert ("fetch", {"limit": ORIGINAL_IMAGE_BATCH, "more": True}) in steps      # topped up although one image is set aside
    assert state == "ready" and detail.startswith("1 images")


def test_the_precheck_tries_at_most_seven_unsure_images_and_every_full_score_one(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(pipeline, "precheck_image", lambda phen, d, pid, *_: calls.append(pid[0]) or ("dead", "x-insufficient: ..."))
    pool = [("a" * 16, 0), ("b" * 16, 0)] + [(c * 16, 1) for c in "cdef"] + [(c * 16, 2) for c in "ghijk"]
    monkeypatch.setattr(pipeline, "screened", lambda d: _graded(pool))
    pipeline.precheck("X", tmp_path)
    assert calls == list("abcdefghi")                     # both full-score images, then seven unsure ones: j and k untried
    calls.clear()
    pool[:0] = [("m" * 16, 0)]                            # a top-up brings a full-score image, and another unsure one
    pool.insert(7, ("n" * 16, 1))
    pipeline.precheck("X", tmp_path)
    assert calls == ["m"]                                 # the full-score image is tried; the unsure ones are spent


def test_the_top_up_stops_once_the_unsure_images_are_spent(monkeypatch, tmp_path):
    pool = [("a" * 16, 0)] + [(c * 16, 1) for c in "cdefghijk"]
    tried = {p: {"state": "dead", "detail": "x"} for p, _ in pool[:8]}           # a and seven unsure ones
    (state, detail), steps = _prepared(monkeypatch, tmp_path, pool, tried)
    assert not any(s[0] == "fetch" for s in steps)
    assert (state, detail) == ("dead", "no-original-image (no image passes the design pre-check)")
    tried.pop("i" * 16)                                                          # six unsure ones tried: the pool is topped up
    (state, detail), steps = _prepared(monkeypatch, tmp_path / "b", pool, tried)
    assert ("fetch", {"limit": ORIGINAL_IMAGE_BATCH, "more": True}) in steps


def test_the_top_up_never_passes_the_cap(monkeypatch, tmp_path):
    pool = [("a" * 16, 0)]
    d = _run_folder(tmp_path, 100)
    monkeypatch.setattr(config, "workspace", lambda: tmp_path)
    monkeypatch.setattr(pipeline, "out_dir", lambda ws, phen: d)
    monkeypatch.setattr(pipeline, "screened", lambda dd: _graded(pool))
    monkeypatch.setattr(pipeline, "precheck", lambda phen, dd: {"a" * 16: {"state": "dead"}})
    steps = []
    monkeypatch.setattr(pipeline, "run_step", lambda phen, step, **options: steps.append((step, options)) or 0)
    pipeline.prepare("X")
    assert ("fetch", {"limit": 20, "more": True}) in steps


def test_the_reading_is_asked_before_the_design(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(pipeline, "run_step", lambda phen, step, **options: seen.append((step, options)) or 0)
    d = tmp_path
    (d / D_PRE / ("a" * 16)).mkdir(parents=True)
    (d / D_PRE / ("a" * 16) / F_DESIGN).write_text(json.dumps({"verdict": "designable"}), encoding="utf-8")
    assert pipeline.precheck_image("X", d, "a" * 16)[0] == "pass"
    assert seen[0] == ("read", {"original_image": "a" * 16, "redo": False})
    assert seen[1][0] == "design"


def test_a_failing_step_is_run_once_more(monkeypatch):
    monkeypatch.setattr(pipeline, "STEP_WAIT_S", 0)
    tries = []

    def step(args):
        tries.append(args.phen)
        raise SystemExit(1)

    monkeypatch.setattr(pipeline, "STEPS", {"card": step})
    assert pipeline.run_step("X", "card") == 1 and len(tries) == pipeline.STEP_TRIES


# ---------------------------------------------------------------- the stored rainbow phenomenon


@pytest.fixture()
def rainbow(tmp_path, monkeypatch):
    run = tmp_path / "scene-design" / "runs" / PHEN
    shutil.copytree(RUN, run)
    row = json.loads((RUN / "pair-row.json").read_text(encoding="utf-8"))
    csvio.write_csv(tmp_path / "data-filtering" / "pair.csv", tuple(row), [row])
    ranking = json.loads((RUN / "ranking.json").read_text(encoding="utf-8"))
    for f in ("precheck.json", "precheck", "02d-reading", "02c-screening"):
        shutil.rmtree(run / f, ignore_errors=True) if (run / f).is_dir() else (run / f).unlink(missing_ok=True)
    (run / "candidates.jsonl").write_text("".join(json.dumps({"original_image_id": r["original_image_id"]}) + "\n" for r in ranking), encoding="utf-8")
    (run / F_EXP).write_text(json.dumps({"verdict": "ok", "payload": {}}), encoding="utf-8")
    monkeypatch.setitem(config._locations, "workspace", tmp_path)
    monkeypatch.setattr(pipeline, "STEP_WAIT_S", 0)
    return tmp_path, run


def test_the_images_are_taken_in_the_stored_order_until_seven_pass(rainbow, monkeypatch):
    ws, run = rainbow
    stored_order = list(json.loads((RUN / "precheck.json").read_text(encoding="utf-8")))[:PRECHECK_TARGET]
    log = []

    def read(args):
        log.append(("read", args.original_image))

    def design(args):
        log.append(("design", args.original_image))
        w = run / D_PRE / args.original_image
        w.mkdir(parents=True, exist_ok=True)
        (w / F_DESIGN).write_text(json.dumps({"verdict": "designable"}), encoding="utf-8")

    monkeypatch.setattr(pipeline, "STEPS", {"read": read, "design": design})
    assert pipeline.run_phenomenon(PHEN) == ("ready", "7 images with a final design")
    assert [e[1] for e in log if e[0] == "read"] == stored_order
    assert [e[1] for e in log if e[0] == "design"] == stored_order
    assert list(json.loads((run / F_PRE).read_text(encoding="utf-8"))) == stored_order


def test_an_image_whose_change_lists_fail_is_not_shown_again(rainbow, monkeypatch):
    ws, run = rainbow
    shown = ["c35b186dcd9cf498", "4c997a1b43386ffd"]
    (run / F_PRE).write_text(json.dumps({p: {"state": "pass"} for p in shown}), encoding="utf-8")
    assert shown_original_images(run) == shown and selectable_original_images(run) == shown
    (run / "selection.json").write_text(json.dumps({"pick": 1, "submitted": "t"}), encoding="utf-8")
    (run / D_PRE / shown[0]).mkdir(parents=True)

    def change_lists(args):
        (run / D_PRE / args.original_image / F_CHANGE_LISTS).write_text(
            json.dumps({"verdict": "not-designable", "death": "no-gold-world", "check_errors": [], "demoted": {"c2": "x"}}), encoding="utf-8")

    monkeypatch.setattr(pipeline, "STEPS", {"change-lists": change_lists})
    state, detail = pipeline.design(PHEN)
    assert state == "reopen"
    entry = json.loads((run.parents[1] / REOPEN).read_text(encoding="utf-8").splitlines()[0])
    assert (entry["phen_id"], entry["original_image"], entry["failure"], entry["death"]) == (PHEN, shown[0], "death", "no-gold-world")
    assert selectable_original_images(run) == shown[1:]
    assert pipeline.design(PHEN)[0] == "reopen" and len((run.parents[1] / REOPEN).read_text(encoding="utf-8").splitlines()) == 1


def test_a_selection_of_none_ends_the_phenomenon(rainbow):
    ws, run = rainbow
    (run / "selection.json").write_text(json.dumps({"pick": 0, "none_reason": "none shows it"}), encoding="utf-8")
    assert pipeline.design(PHEN) == ("dead", "no-original-image (human selection): none shows it")
