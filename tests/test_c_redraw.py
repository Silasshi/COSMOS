"""The redraw loop: its money, reserved before a draw and settled after it; the images it takes up (those the
first checker did not call drawn, released phenomena too); a loop taken up where it stopped; the rewrite from the
check's reasons and its check; the image check's record of a promoted image; a failed loop's images checked again under
the check in force and one picked; and the author's acceptance of an image over the check."""
import pytest
from cosmos import ask, config
from cosmos.io import read_json, sha256_file, write_json
from cosmos.paths import F_SCENE
from cosmos.providers import CHANNELS
from construction.c_generation import editing, image_check, instruction as ins, judge, redraw

from test_c_fixtures import card


@pytest.fixture(autouse=True)
def evaluation_folder(tmp_path, monkeypatch):
    """The image check's records live in the evaluation folder, apart from the workspace."""
    ev = tmp_path / "evaluation"
    ev.mkdir()
    monkeypatch.setitem(config._locations, "evaluation", ev)
    return ev


def test_a_draw_is_started_only_while_its_estimate_fits_what_is_left():
    m = redraw.Money(0.10)
    assert m.reserve(0.06) and not m.reserve(0.06)        # the second would overrun
    m.settle(0.06, 0.05)
    assert round(m.left, 6) == 0.05 and round(m.spent, 6) == 0.05 and m.reserve(0.05)


def released_phenomenon(ws, monkeypatch):
    """One released phenomenon whose real image the first checker called extra-change; the check and its
    second checker's twin on file. Returns the phenomenon's image folder and the image check's folder."""
    from PIL import Image
    monkeypatch.setattr(redraw.judge, "phenomena", lambda ws, only: ["phen-1"])
    d, checks = ins.run_dir(ws, "phen-1"), redraw.image_checks(ws)
    Image.new("RGB", (64, 48), (200, 200, 200)).save(d / "working-base.png")
    (d / "02-editing" / "c1").mkdir(parents=True)
    Image.new("RGB", (64, 48), (10, 10, 10)).save(d / "02-editing" / "c1" / "1.png")
    sha = sha256_file(d / "02-editing" / "c1" / "1.png")
    write_json(d / "02-base.json", {"working_base": "working-base.png", "working_size": [64, 48]})
    write_json(d / "01-editing-instructions.json", {"prompt_version": "1.0", "payload": {"versions": [], "preserve": ""},
                                            "variants": [{"candidate_id": "c1", "is_real": True, "images": 1, "sent": ins.assemble_real(ins.frozen())}]})
    write_json(d / "03-review.json", {"variants": [{"candidate_id": "c1", "is_real": True, "state": "live",
                                                    "image": {"file": "02-editing/c1/1.png", "sha256": sha}}]})
    write_json(d / "03-causal-chain.json", {"payload": {"versions": [{"id": "c1", "en": "the photograph as it is"}]}})
    write_json(ins.scene_dir(ws, "phen-1") / F_SCENE, {"phenomenon_name_id": "name-1", "pair": {"phenomenon": "a rainbow"},
                                                       "candidates": [{"id": "c1", "is_real": True, "changes": []}]})
    write_json(judge.blind_dir(ws, "phen-1") / "c1" / "judge.json", {"verdict": "drawn", "image_sha256": sha})
    first = {"phen_id": "phen-1", "phenomenon_name_id": "name-1", "batch": 1, "cid": "c1", "is_real": True, "reader": image_check.CHECKERS["opus"],
             "image": {"file": "image-construction/runs/phen-1/02-editing/c1/1.png", "sha256": sha}, "check_errors": [],
             "verdict": "extra-change", "reason": "the rocks are scribbled over"}
    write_json(checks / "phen-1" / "c1-opus.json", first)
    write_json(checks / "phen-1" / "c1-sol.json", {**first, "reader": image_check.CHECKERS["sol"], "verdict": "drawn"})
    return d, checks


def fake_draws_and_checks(monkeypatch, verdicts):
    """The image endpoint and the checker faked: every draw a new picture with its call record, every check the next
    verdict. Returns what was drawn and asked; "pause" set after a check ends the run's minutes."""
    from PIL import Image
    state = {"drawn": [], "asked": [], "pause": False, "pause_after_check": False}

    def edit(rd, png, base_sha, size, cand, k, sent, sha, pv):
        out = rd / "02-editing" / cand / f"{k}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 48), (len(state["drawn"]) * 50, 0, 0)).save(out)
        state["drawn"].append(k)
        rec = {"step": "edit", "candidate_id": cand, "k": k, "attempt": 1, "model": editing.EDIT_MODEL, "provider": editing.EDIT_PROVIDER,
               "billing": "openai", "sent": sent, "sent_sha256": sha, "time": "20261001T000000Z", "cost_usd": 0.1, "generation_id": f"g{k}",
               "output": {"file": out.relative_to(rd).as_posix(), "sha256": sha256_file(out), "size": [64, 48]}}
        write_json(rd / "calls" / f"edit-{cand}-{k}-a1-{len(state['drawn'])}.json", rec)
        return rec

    def claude(system, user, images, model="", effort="", **kw):
        state["asked"].append((model, effort, [p.name for p in images], user))
        state["pause"] = state["pause_after_check"]
        n = len(state["asked"])
        return {"text": f'{{"verdict": "{verdicts[n - 1]}", "reason": "look {n}"}}', "model_actual": model, "response_id": "", "usage": {}}

    monkeypatch.setattr(editing, "call_edit", edit)
    monkeypatch.setitem(CHANNELS, "anthropic", claude)
    monkeypatch.setattr(redraw, "on_time", lambda deadline, minutes: (_ for _ in ()).throw(redraw.Paused()) if state["pause"] else None)
    return state


def test_a_released_image_the_first_check_did_not_call_drawn_is_redrawn_until_it_does_and_its_record_follows(tmp_path, monkeypatch):
    d, checks = released_phenomenon(tmp_path, monkeypatch)
    [(phen, img, first)] = redraw.flagged(tmp_path, [])                      # a listed phenomenon is flagged like any other
    assert (phen, img["cid"], first["verdict"]) == ("phen-1", "c1", "extra-change")
    state = fake_draws_and_checks(monkeypatch, ["partly-drawn", "drawn"])
    drawn, asked = state["drawn"], state["asked"]
    state["pause_after_check"] = True                                        # the run's minutes end after the first check
    with pytest.raises(redraw.Paused):
        redraw.loop(tmp_path, phen, img, first, redraw.Money(1.0))
    assert drawn == [1] and len(asked) == 1
    state["pause"] = state["pause_after_check"] = False
    res = redraw.loop(tmp_path, phen, img, first, redraw.Money(1.0))        # taken up where it was: image 1 is not drawn or asked again
    assert drawn == [1, 2] and len(asked) == 2 and res["state"] == "passed" and res["image"]["k"] == 2
    assert all(m == "claude-opus-5-5" and e == "high" and n == ["1.jpg", "2.jpg"] and "None given." in u for m, e, n, u in asked)
    assert not list(d.glob("05-redraw/c1/r*/rewrite.json"))                # the real version is only drawn again
    redraw.promote(tmp_path, phen, "author", "the check did not call it drawn", "reviewer")
    rec = read_json(checks / "phen-1" / "c1-opus.json")
    assert rec["verdict"] == "drawn" and rec["image"] == {"file": "image-construction/runs/phen-1/02-editing/c1/1.png",
                                                         "sha256": sha256_file(d / "02-editing" / "c1" / "1.png")}
    assert {f.name for f in (checks / "phen-1" / "attempts" / "1").iterdir()} == {"c1-opus.json", "c1-sol.json"}
    assert list((checks / "phen-1" / "calls").glob("judge-*.json"))
    assert not (judge.blind_dir(tmp_path, "phen-1") / "c1" / "judge.json").exists()   # the construction's judgement was of the old image
    assert redraw.flagged(tmp_path, []) == []
    events = (ins.scene_dir(tmp_path, "phen-1") / "events.jsonl").read_text(encoding="utf-8")
    assert "redrawn image put in place" in events


def test_a_counterfactual_version_is_rewritten_each_round_from_the_checks_reasons(tmp_path, monkeypatch):
    released_phenomenon(tmp_path, monkeypatch)
    [(phen, img, first)] = redraw.flagged(tmp_path, [])
    img, first = {**img, "is_real": False}, {**first, "is_real": False}
    state, seen = fake_draws_and_checks(monkeypatch, ["partly-drawn"] * 6), []
    monkeypatch.setattr(redraw, "revise", lambda ws, phen, cid, rd, history, deadline, removal=False: seen.append(list(history)) or (
        f"string {len(seen)}", [{"fact": "q1", "text": f"sentence {len(seen)}"}], "Keep the hills."))
    res = redraw.loop(tmp_path, phen, img, first, redraw.Money(1.0))
    assert res["state"] == "failed" and len(res["rounds"]) == redraw.MAX_ROUNDS and len(state["drawn"]) == 6
    assert seen[0] == ["the image under review: extra-change: the rocks are scribbled over"]
    assert seen[2][-2:] == ["round 2, image 1: partly-drawn: look 3", "round 2, image 2: partly-drawn: look 4"]


def test_a_failed_version_gets_a_third_loop_only_when_named(tmp_path, monkeypatch):
    released_phenomenon(tmp_path, monkeypatch)
    [(phen, img, first)] = redraw.flagged(tmp_path, [])
    img, first = {**img, "is_real": False}, {**first, "is_real": False}
    state = fake_draws_and_checks(monkeypatch, ["partly-drawn"] * 18)
    monkeypatch.setattr(redraw, "revise", lambda ws, phen, cid, rd, history, deadline, removal=False: (
        "string", [{"fact": "q1", "text": "sentence"}], "Keep the hills."))
    run = lambda **kw: redraw.loop(tmp_path, phen, img, first, redraw.Money(9.0), **kw)["state"]  # noqa: E731
    assert run() == "failed" and run(retry=True) == "failed" and len(state["drawn"]) == 12     # the loop and its retry
    assert run(retry=True) == "failed" and len(state["drawn"]) == 12                           # never a third...
    assert run(named=True) == "failed" and len(state["drawn"]) == 18                           # ...unless the version is named
    assert len(list((redraw.loop_dir(tmp_path, phen, "c1") / "attempts").glob("*/result.json"))) == 2


def test_a_version_the_check_called_drawn_is_redrawn_from_a_finding_given_for_it(tmp_path, monkeypatch):
    d, _ = released_phenomenon(tmp_path, monkeypatch)
    state = fake_draws_and_checks(monkeypatch, ["drawn", "drawn"])
    [(phen, img, first)] = redraw.flagged(tmp_path, [])
    redraw.loop(tmp_path, phen, img, first, redraw.Money(1.0))
    redraw.promote(tmp_path, phen, "author", "the check did not call it drawn", "reviewer")
    assert redraw.flagged(tmp_path, []) == []                                 # its check now calls it drawn
    judgements, loop = [], redraw.loop
    monkeypatch.setattr(redraw, "loop", lambda *a: judgements.append((a[3]["verdict"], a[3]["reason"], a[7])) or loop(*a))
    redraw.cmd_run(tmp_path, [], 1, 1.0, again=["phen-1/c1"], finding="extra-change: the comma shape is gone")
    assert judgements == [("extra-change", "the comma shape is gone", True)] and len(state["drawn"]) == 2
    assert read_json(d / "05-redraw" / "c1" / "attempts" / "1" / "result.json")["promoted"]   # the loop put in place
    assert read_json(d / "05-redraw" / "c1" / "result.json")["state"] == "passed"


def failed_loop_with_a_plain_pass(ws, d):
    """The phenomenon's version c1 after a loop that failed: its one round drew an image whose plain judgement called
    it drawn and whose judgement with the blind doubts did not. Returns the image's file in the image folder."""
    from PIL import Image
    rd, sent = d / "05-redraw" / "c1" / "r1", ins.assemble_real(ins.frozen())
    (rd / "02-editing" / "c1").mkdir(parents=True)
    Image.new("RGB", (64, 48), (90, 90, 90)).save(rd / "02-editing" / "c1" / "1.png")
    sha = sha256_file(rd / "02-editing" / "c1" / "1.png")
    write_json(rd / "judge-1.json", {"verdict": "drawn", "image_sha256": sha, "written": "20261017T120000Z"})
    write_json(rd / "blind-1" / "judge.json", {"verdict": "partly-drawn", "image_sha256": sha})
    write_json(rd / "calls" / "edit-c1-1-a1-20261017T115900Z.json",
               {"step": "edit", "candidate_id": "c1", "k": 1, "attempt": 1, "model": editing.EDIT_MODEL, "provider": editing.EDIT_PROVIDER,
                "billing": "openai", "sent": sent, "sent_sha256": redraw.hashlib.sha256(sent.encode("utf-8")).hexdigest(),
                "time": "20261017T115900Z", "cost_usd": 0.1, "generation_id": "g1",
                "output": {"file": "02-editing/c1/1.png", "sha256": sha, "size": [64, 48]}})
    write_json(d / "05-redraw" / "c1" / "result.json", {"state": "failed", "why": "no image found drawn in 3 rounds", "rounds": [
        {"round": 1, "sent": sent, "sentences": [], "judgements": [{"k": 1, "file": "05-redraw/c1/r1/02-editing/c1/1.png", "sha256": sha,
                                                               "verdict": "partly-drawn", "reason": "with the doubts"}]}]})
    return "05-redraw/c1/r1/02-editing/c1/1.png"


def test_a_failed_loops_image_its_plain_judgement_passed_is_checked_again_picked_and_put_in_place(tmp_path, monkeypatch):
    d, checks = released_phenomenon(tmp_path, monkeypatch)
    image = failed_loop_with_a_plain_pass(tmp_path, d)
    state = fake_draws_and_checks(monkeypatch, ["drawn"])
    redraw.cmd_recheck(tmp_path, ["phen-1"], 1)
    assert len(state["asked"]) == 1 and state["drawn"] == []                   # the image in place has its check on file already
    assert read_json(checks / "phen-1" / "c1-opus.json")["verdict"] == "extra-change"
    redraw.pick(tmp_path, "phen-1", "c1", image, "author", "drawn under the check in force")
    res = read_json(d / "05-redraw" / "c1" / "result.json")
    assert res["state"] == "passed" and res["image"]["verdict"] == "drawn" and res["picked"]["failed_why"] and res["rounds"]
    redraw.promote(tmp_path, "phen-1", "author", "drawn under the check in force", "reviewer")
    assert sha256_file(d / "02-editing" / "c1" / "1.png") == res["image"]["sha256"]
    assert read_json(checks / "phen-1" / "c1-opus.json")["verdict"] == "drawn" and not (checks / "phen-1" / "c1-author.json").exists()
    assert redraw.flagged(tmp_path, []) == []


def test_the_author_may_accept_an_image_over_the_check_and_the_checks_record_stays(tmp_path, monkeypatch):
    d, checks = released_phenomenon(tmp_path, monkeypatch)
    image = failed_loop_with_a_plain_pass(tmp_path, d)
    fake_draws_and_checks(monkeypatch, ["partly-drawn"])
    redraw.cmd_recheck(tmp_path, ["phen-1"], 1)
    with pytest.raises(SystemExit):
        redraw.pick(tmp_path, "phen-1", "c1", image, "author", "looks right")         # the check did not call it drawn
    redraw.pick(tmp_path, "phen-1", "c1", "02-editing/c1/1.png", "author", "the rocks are as in the photograph", over_check=True)
    acc = read_json(checks / "phen-1" / "c1-author.json")
    assert acc["verdict"] == "drawn" and acc["check_verdict"] == "extra-change" and acc["by"] == "author"
    assert read_json(checks / "phen-1" / "c1-opus.json")["verdict"] == "extra-change"
    assert redraw.flagged(tmp_path, []) == []                                   # accepted: not taken up by a loop


def test_a_rewrite_may_state_a_fact_place_by_place_and_end_with_kept_features():
    check = redraw.revise_check(["q2", "q5"], ["q1", "q7"], ["unchanged"])
    s = lambda f, t="The sky is pale.": {"fact": f, "text": t}  # noqa: E731
    assert check({"sentences": [s("q2"), s("q5")]}) == []
    assert check({"sentences": [s("q2"), s("q2"), s("q5"), s("q7")]}) == []          # q2 in two places, a kept feature
    assert check({"sentences": [s("q5"), s("q2")]})                                  # out of order
    assert check({"sentences": [s("q2"), s("q5"), s("q2")]})                         # q2 split apart
    assert check({"sentences": [s("q2"), s("q5"), s("q9")]})                         # not a kept fact
    assert check({"sentences": [s("q2"), s("q5", "The sky is unchanged.")]})          # banned word


def test_a_rewrite_leaves_out_numbered_parts_of_the_shared_preserve_and_code_assembles_the_rest():
    shared = "The locomotive and its chimney keep their shapes, the open air around them stays clear, and the trees behind stand tall."
    parts = redraw.preserve_parts(shared)
    assert parts == ["The locomotive and its chimney keep their shapes,", "the open air around them stays clear,", "and the trees behind stand tall."]
    assert redraw.kept_preserve(parts, set()) == shared
    assert redraw.kept_preserve(parts, {2}) == "The locomotive and its chimney keep their shapes, and the trees behind stand tall."
    assert redraw.kept_preserve(parts, {3}) == "The locomotive and its chimney keep their shapes, the open air around them stays clear."
    assert redraw.kept_preserve(parts, {1}) == "The open air around them stays clear, and the trees behind stand tall."
    check = redraw.revise_check(["q2"], [], [], len(parts))
    s = {"fact": "q2", "text": "A thin white haze lies over the whole picture."}
    assert check({"sentences": [s], "leave_out": []}) == []
    assert check({"sentences": [s], "leave_out": [{"part": 2, "why": "the plume is gone"}]}) == []
    assert check({"sentences": [s], "leave_out": [{"part": 4, "why": "x"}]})                       # no such part
    assert check({"sentences": [s], "leave_out": [{"part": 2, "why": ""}]})                        # no reason
    assert check({"sentences": [s], "leave_out": [{"part": n, "why": "x"} for n in (1, 2, 3)]})   # nothing kept


def test_a_run_allowed_to_name_a_removal_lifts_only_the_removal_verbs(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(ask, "ask", lambda rd, step, prompt, slots, imgs, check: (
        seen.update(slots=slots, check=check) or ({"sentences": [{"fact": "q2", "text": "Remove the steam plume."}], "leave_out": []}, [])))
    monkeypatch.setattr(ins, "load_card", lambda ws, phen: {})
    monkeypatch.setattr(ins, "writer_slots", lambda card, fr: {"grid": "", "subject": "", "frame": "", "kept": "", "versions": "c2 (x)"})
    monkeypatch.setattr(ins, "kept_facts", lambda card, fr: [])
    monkeypatch.setattr(ins, "law_names", lambda card: [])
    d = ins.run_dir(tmp_path, "phen-1")
    write_json(d / "01-editing-instructions.json", {"frame": ["q2"], "payload": {"preserve": "Keep it.", "versions": [
        {"id": "c2", "sentences": [{"fact": "q2", "text": "A haze."}]}]}})
    sent, sentences, kept = redraw.revise(tmp_path, "phen-1", "c2", tmp_path / "r1", [], removal=True)
    assert "remove" not in seen["slots"]["banned"].split(", ") and "not" in seen["slots"]["banned"].split(", ")
    assert seen["slots"]["removal"].startswith("allowed") and kept == "Keep it." and "Remove the steam plume." in sent
    assert redraw.revise(tmp_path, "phen-1", "c2", tmp_path / "r1", [])[2] == "Keep it."      # the round's rewrite used again
    assert seen["check"]({"sentences": [{"fact": "q2", "text": "Remove the plume."}], "leave_out": []}) == []
    redraw.revise(tmp_path, "phen-1", "c2", tmp_path / "r2", [])
    assert "remove" in seen["slots"]["banned"].split(", ") and seen["slots"]["removal"].startswith("not allowed")


def test_the_author_may_amend_a_versions_change_list_while_the_frame_stays(tmp_path):
    ws = tmp_path
    scene, d = ins.scene_dir(ws, "phen-1"), ins.run_dir(ws, "phen-1")
    write_json(scene / F_SCENE, card())
    write_json(d / "01-editing-instructions.json", {"card_sha256": sha256_file(scene / F_SCENE), "frame": ["q4"], "payload": {}})
    before = sha256_file(scene / F_SCENE)
    redraw.amend(ws, "phen-1", "c2", [{"op": "replace", "fact": "q4", "to": "blue", "appearance": "Each flame is a slim pale blue tongue.",
                                        "like": "q9"}], "author", "the list contradicted its causal chain line")
    amended = read_json(scene / F_SCENE)
    assert next(c for c in amended["candidates"] if c["id"] == "c2")["changes"][0]["appearance"] == "Each flame is a slim pale blue tongue."
    prompts = read_json(d / "01-editing-instructions.json")
    assert prompts["card_sha256"] == sha256_file(scene / F_SCENE) != before
    assert prompts["amended"][0]["card_sha256_before"] == before and list(scene.glob("attempts/*/" + F_SCENE))
    assert "change list amended" in (scene / "events.jsonl").read_text(encoding="utf-8")
    checks = redraw.image_checks(ws) / "phen-1"
    write_json(checks / "attempts" / "1" / "c2-opus.json", {"verdict": "drawn"})      # of the image, against the list before
    redraw.amend(ws, "phen-1", "c2", [{"op": "replace", "fact": "q4", "to": "blue", "appearance": "Each flame is blue.", "like": "q9"}],
                 "author", "again")
    assert not list(checks.glob("attempts/*/c2-opus.json")) and list(checks.glob("before-amendment/*/attempts/1/c2-opus.json"))
    with pytest.raises(SystemExit):                                           # a look of its own for q9 would add it to the frame
        redraw.amend(ws, "phen-1", "c2", [{"op": "add", "fact": "q9", "to": "a wick", "appearance": "A short black wick."}], "author", "x")
    with pytest.raises(SystemExit):
        redraw.amend(ws, "phen-1", "c2", [{"op": "remove", "fact": "q8"}], "author", "x")      # not on the card


def test_an_amendment_may_redesign_a_version_its_fields_and_causal_chain_line_too(tmp_path):
    ws = tmp_path
    scene, d = ins.scene_dir(ws, "phen-1"), ins.run_dir(ws, "phen-1")
    write_json(scene / F_SCENE, card())
    write_json(d / "01-editing-instructions.json", {"card_sha256": sha256_file(scene / F_SCENE), "frame": ["q4"], "payload": {}})
    write_json(d / "03-causal-chain.json", {"payload": {"versions": [{"id": "c2", "en": "old", "rl": "<reviewer text>"}]}})
    redraw.amend(ws, "phen-1", "c2", [], "author", "redesign", fields={"constant": "a new constant"},
                 arrow={"en": "new", "rl": "<new reviewer text>"})
    assert next(c for c in read_json(scene / F_SCENE)["candidates"] if c["id"] == "c2")["constant"] == "a new constant"
    chain = read_json(d / "03-causal-chain.json")
    assert chain["payload"]["versions"][0] == {"id": "c2", "en": "new", "rl": "<new reviewer text>"} and list(d.glob("attempts/*/03-causal-chain.json"))
    with pytest.raises(SystemExit):
        redraw.amend(ws, "phen-1", "c2", [], "author", "x", fields={"is_real": True})
