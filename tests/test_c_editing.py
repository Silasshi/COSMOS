"""Step c, drawing: working sizes, the working base, drawing against the faked image endpoint, the
summary of the images and the cost from the tokens."""
import math

import pytest
from cosmos.io import read_json, write_json
from cosmos.providers import openai_api
from construction.c_generation import editing, instruction as ins

from test_c_fixtures import USAGE, USAGE_USD, card, edit_run, install_openai

SNAPSHOT = editing.EDIT_MODEL


def legal(W, H):
    return W % 16 == 0 and H % 16 == 0 and editing.MIN_PIXELS <= W * H <= editing.MAX_PIXELS and 1 / 3 <= W / H <= 3


@pytest.mark.parametrize("w,h", [(1919, 1008), (652, 556), (1433, 2925), (1600, 2138), (1023, 732), (889, 1000), (4000, 1000)])
def test_working_size_is_legal_and_keeps_the_aspect(w, h):
    W, H = editing.working_size(w, h)
    assert legal(W, H)
    assert abs(math.log((W / H) / min(max(w / h, 1 / 3), 3))) < 0.03


def test_working_size_of_an_image_already_legal_is_its_own():
    assert editing.working_size(1919, 1008) == (1920, 1008)


def test_the_working_base_is_the_original_image_scaled_and_nothing_else(tmp_path):
    from PIL import Image
    c = card()
    c["original_image"]["local_file"] = "p.png"
    scene = tmp_path / "scene-design" / "runs" / "phen-1"
    write_json(scene / "scene-card.json", c)
    (scene / "candidates").mkdir()
    Image.new("RGB", (652, 556), (10, 20, 30)).save(scene / "candidates" / "p.png")
    rec = editing.cmd_base(tmp_path, "phen-1")
    d = ins.run_dir(tmp_path, "phen-1")
    assert sorted(p.name for p in d.iterdir()) == ["02-base.json", "working-base.png"]
    assert Image.open(d / "working-base.png").size == tuple(rec["working_size"]) == editing.working_size(652, 556)


def test_the_summary_counts_only_the_edit_attempts(tmp_path):
    edit_run(tmp_path)
    rec = editing.summarize(tmp_path, "phen-1")             # the writer's call sits in calls/; nothing drawn yet
    assert (rec["calls"], rec["failed_calls"], rec["cost_usd"]) == (0, 0, 0.0)
    assert rec["problems"] == ["c1 #1: no image", "c2 #1: no image", "c2 #2: no image"] and rec["state"] == "problems"


def test_drawing_a_phenomenon_records_every_attempt_and_summarizes_the_images(tmp_path, monkeypatch):
    edit_run(tmp_path)
    fake = install_openai(monkeypatch, (32, 16))
    rec = editing.cmd_edit(tmp_path, "phen-1")
    assert rec["state"] == "done" and rec["problems"] == [] and rec["snapshot"] == SNAPSHOT
    assert [len(v["images"]) for v in rec["variants"]] == [1, 2]
    assert (rec["calls"], rec["failed_calls"]) == (4, 1)          # the 500 is recorded and retried; the writer's call is not an edit
    assert rec["cost_usd"] == pytest.approx(3 * USAGE_USD)         # three images; the writer's 0.05 is not what was paid
    assert {s["model"] for s in fake.sent} == {"gpt-image-2.5-sunburst-2026-09-08"} and {s["quality"] for s in fake.sent} == {"high"}
    assert sorted(i["generation_id"] for v in rec["variants"] for i in v["images"]) == ["req-2", "req-3", "req-4"]
    assert editing.plan(tmp_path, "phen-1") == [] and editing.estimate(tmp_path, "phen-1")["images"] == 0


def test_the_cost_of_a_call_comes_from_its_tokens():
    assert openai_api.image_cost(USAGE) == pytest.approx(USAGE_USD)
    assert openai_api.image_cost(None) == 0.0
    assert openai_api.image_cost({"input_tokens": 1000, "output_tokens": 100}) == pytest.approx((1000 * 8 + 100 * 30) / 1e6)


def test_a_refused_key_stops_the_run_at_once(tmp_path, monkeypatch):
    d = edit_run(tmp_path)
    install_openai(monkeypatch, (32, 16))
    monkeypatch.setattr(openai_api, "images_edit", lambda form, png, timeout_s=900.0: type("R", (), {
        "status_code": 401, "text": "{}", "headers": {"content-type": "application/json"}, "json": lambda self: {"error": "bad key"}})())
    with pytest.raises(editing.Stop):
        editing.call_edit(d, b"x", "sha", (32, 16), "c1", 1, "text", "sha", "v")
    assert list((d / "calls").glob("edit-c1-1-a1-*.json"))             # the refused try is on record


def test_an_image_drawn_through_openrouter_keeps_the_snapshot_its_lookup_found(tmp_path):
    from PIL import Image
    d = edit_run(tmp_path)
    for cand, k in editing.plan(tmp_path, "phen-1"):
        out = d / "02-editing" / cand / f"{k}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (32, 16)).save(out)
        gid = f"gen-{cand}-{k}"
        write_json(d / "calls" / f"edit-{cand}-{k}-a1-20261003T000000Z.json", {
            "step": "edit", "candidate_id": cand, "k": k, "attempt": 1, "model": "openai/gpt-image-2.5-sunburst",
            "billing": "openrouter", "time": "20261003T000000Z", "sent": next(v["sent"] for v in read_json(
                d / "01-editing-instructions.json")["variants"] if v["candidate_id"] == cand), "generation_id": gid, "cost_usd": 0.05,
            "output": {"file": out.relative_to(d).as_posix(), "sha256": editing.sha256_file(out), "size": [32, 16]}})
        write_json(d / "calls" / f"served-{gid}.json", {"generation_id": gid, "model": "openai/gpt-image-2.5-sunburst-20260908",
                                                        "provider": "OpenAI"})
    rec = editing.summarize(tmp_path, "phen-1")
    assert rec["state"] == "done" and rec["snapshot"] == "openai/gpt-image-2.5-sunburst-20260908"


def test_a_phenomenon_drawn_by_two_snapshots_is_left_for_the_next_wave(tmp_path, monkeypatch):
    d = edit_run(tmp_path)
    install_openai(monkeypatch, (32, 16))
    editing.cmd_edit(tmp_path, "phen-1")
    f = sorted((d / "calls").glob("edit-c2-2-*.json"))[-1]          # one image drawn by another snapshot
    write_json(f, {**read_json(f), "model": "gpt-image-2.5-sunburst-2026-10-01"})
    rec = editing.summarize(tmp_path, "phen-1")
    assert rec["state"] == "next wave" and rec["snapshot"] == ""
    assert any("more than one snapshot" in p for p in rec["problems"])
