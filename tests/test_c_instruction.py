"""Step c, editing instructions: the frame of a phenomenon, the writer's check, the string sent and the
assembly of it again from a stored reply."""
import hashlib

import pytest
from cosmos.io import read_json, sha256_file, write_json
from cosmos.paths import F_SCENE
from construction.c_generation import editing, instruction as ins

from test_c_fixtures import card, edit_run, check, payload


def test_frame_is_the_whole_picture_facts_some_version_changes():
    c = card()
    assert [g["id"] for g in ins.golds(c)] == ["c1", "c2"]          # the real version first, distractors left out
    assert ins.frame(c) == ["q4"]                                    # q5 kept as it is, q7@E1 only a hint
    assert ins.value_of(c, c["candidates"][1], "q4")["answer"] == "yellow"
    assert ins.value_of(c, c["candidates"][0], "q4")["appearance"] == "Each flame is a slim blue tongue."
    assert ins.kept_facts(c, ["q4"]) == ["q9", "q1"]
    c["editing"]["scene_invariants"].append("q5")                 # "above none": kept only by a negation
    assert ins.kept_facts(c, ["q4"]) == ["q9", "q1"]
    c["candidates"][0]["changes"].append({"fact": "q9", "to": "a wick", "appearance": "A short black wick stands upright in the oil."})
    assert ins.frame(c) == ["q4", "q9"]                              # same answer, a look of its own: drawn, and no longer kept
    assert ins.value_of(c, c["candidates"][0], "q9")["appearance"] == "A short black wick stands upright in the oil."
    assert ins.value_of(c, c["candidates"][1], "q9") == {"answer": "a wick", "appearance": "", "like": ""}
    assert ins.kept_facts(c, ins.frame(c)) == ["q1"]


def test_a_paired_fact_is_kept_unless_a_version_changes_it():
    c = card()
    c["original_image"]["reading"]["facts"].append({"id": "q10", "q": "q10", "kind": "whole", "serves": "paired",
                                           "question": "Is the flame mirrored in the oil?", "answer": "a yellow reflection"})
    assert ins.kept_facts(c, ["q4"]) == ["q9", "q1", "q10"]       # listed by no design: kept by its question's role
    assert ins.kept_facts(c, ["q4", "q10"]) == ["q9", "q1"]       # changed by a version: never kept


def test_a_version_that_changes_only_cells_puts_their_question_in_the_frame():
    c = card()
    c["candidates"][0]["changes"] = [{"fact": "q7@E1", "to": "blue", "appearance": "The tip in E1 is blue."}]
    assert ins.frame(c) == ["q7"]
    assert "E1: blue" in ins.value_of(c, c["candidates"][0], "q7")["answer"]


def test_writer_check_passes_a_clean_reply_and_ignores_the_review_lines():
    assert check()(payload()) == []


@pytest.mark.parametrize("text,word", [("The flame has no yellow.", "no"), ("The flame in B3 is blue.", "B3"),
                                       ("A wider blue flame.", "wider"), ("The original blue flame.", "original"),
                                       ("The flame isn't yellow.", "isn't"), ("The flames in row 2 glow blue.", "row 2"),
                                       ("Blue light from Planck's law.", "Planck's law")])
def test_writer_check_catches_banned_words_and_cell_names(text, word):
    errs = check()(payload(c2=text))
    assert errs and word in errs[0]


def test_writer_check_wants_every_version_and_every_fact_once():
    p = payload()
    p["versions"][1]["sentences"] = []
    assert any("one sentence per fact" in e for e in check()(p))
    p = payload()
    p["versions"].pop()
    assert any("versions must be exactly" in e for e in check()(p))


def test_the_string_sent_is_the_frozen_template_filled_once():
    fz = ins.frozen()
    sent = ins.assemble(fz, ["A blue flame.", "A dark wick {{target}}."], "The lamps.")
    assert sent == f"{fz['opener']}\nTarget: A blue flame. A dark wick {{{{target}}}}.\nPreserve: The lamps."


def test_the_real_string_is_the_opener_and_the_reproduce_sentence():
    fz = ins.frozen()
    real = ins.sent_for(fz, {"candidate_id": "c1", "is_real": True}, payload())
    opener, reproduce = real.split("\n")
    assert opener == fz["opener"] and reproduce.startswith("Reproduce this photograph")
    assert "Target:" not in real and "Preserve:" not in real                  # the writer's real sentences are not sent
    assert ins.banned_in(reproduce, fz["negation"] + fz["status"]) == []        # positive, nothing tied to an earlier image
    cf = ins.sent_for(fz, {"candidate_id": "c2", "is_real": False}, payload())
    assert cf == ins.assemble(fz, ["Each flame is a slim blue tongue."], "The clay lamps and the wicks.")


def test_a_version_with_its_own_preserve_is_assembled_with_it():
    fz = ins.frozen()
    p = {"preserve": "Keep the hills and the plume.", "versions": [
        {"id": "c2", "sentences": [{"fact": "q2", "text": "A haze."}], "preserve": "Keep the hills."},
        {"id": "c3", "sentences": [{"fact": "q2", "text": "Fog."}]}]}
    assert ins.sent_for(fz, {"is_real": False, "candidate_id": "c2"}, p) == ins.assemble(fz, ["A haze."], "Keep the hills.")
    assert ins.sent_for(fz, {"is_real": False, "candidate_id": "c3"}, p) == ins.assemble(fz, ["Fog."], "Keep the hills and the plume.")


def test_assembling_again_draws_again_only_the_versions_whose_string_changed(tmp_path):
    fz = ins.frozen()
    card_f = tmp_path / "scene-design" / "runs" / "phen-1" / F_SCENE
    write_json(card_f, card())
    d = ins.run_dir(tmp_path, "phen-1")
    old_real = ins.assemble(fz, ["Each flame is a yellow tongue with a blue base."], "The clay lamps and the wicks.")
    old = {"phen_id": "phen-1", "card_sha256": sha256_file(card_f), "prompt_version": "v3.0", "prompt_file_sha256": "old",
           "writer": {"model": "m"}, "frame": ["q4"], "check_errors": [], "written": "W", "payload": payload(),
           "variants": [{"candidate_id": "c1", "is_real": True, "sent": old_real},
                        {"candidate_id": "c2", "is_real": False, "sent": ins.sent_for(fz, {"candidate_id": "c2", "is_real": False}, payload())}]}
    write_json(d / "01-editing-instructions.json", old)
    for rel in ("02-editing/c1/1.png", "02-editing/c2/1.png"):
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(b"x")

    rec = ins.cmd_instruction(tmp_path, "phen-1", reassemble=True)             # no writer call: nothing is patched to answer one
    by = {v["candidate_id"]: v for v in rec["variants"]}
    assert by["c1"]["sent"] == ins.assemble_real(fz) and by["c2"]["sent"] == old["variants"][1]["sent"]
    assert by["c1"]["sent_sha256"] == hashlib.sha256(by["c1"]["sent"].encode("utf-8")).hexdigest()
    assert rec["written"] == "W" and rec["reassembled"]["from_prompt_file_sha256"] == "old" and ins.string_errors(rec) == []
    a = d / "attempts" / "1"
    assert read_json(a / "01-editing-instructions.json") == old
    assert (a / "02-editing/c1/1.png").exists() and not (d / "02-editing/c1").exists() and (d / "02-editing/c2/1.png").exists()
    assert editing.plan(tmp_path, "phen-1") == [("c1", 1)]                   # one image a version; c2's is still its own

    rec["variants"][0]["sent"] = old_real                                        # a string that is not the assembly is never drawn
    assert ins.string_errors(rec) and "c1" in ins.string_errors(rec)[0]
    c = card()
    c["candidates"][0]["changes"][0]["to"] = "green"
    write_json(card_f, c)
    with pytest.raises(SystemExit):                                              # a changed card is written again, not reassembled
        ins.cmd_instruction(tmp_path, "phen-1", reassemble=True)


def test_the_writer_is_asked_once_and_its_reply_assembled(tmp_path, monkeypatch):
    write_json(tmp_path / "scene-design" / "runs" / "phen-1" / F_SCENE, card())
    asked = []

    def ask(step_dir, step, prompt_file, slots, images, check_fn):
        asked.append((step, slots["frame"]))
        return payload(), check_fn(payload())
    monkeypatch.setattr(ins.ask, "ask", ask)
    rec = ins.cmd_instruction(tmp_path, "phen-1")
    assert asked == [("editing-instruction", "q4 (whole picture): What colour is the flame?")] and rec["check_errors"] == []
    assert [v["candidate_id"] for v in rec["variants"]] == ["c1", "c2"] and ins.string_errors(rec) == []
    assert ins.cmd_instruction(tmp_path, "phen-1") == read_json(edit_dir(tmp_path) / "01-editing-instructions.json") and len(asked) == 1


def edit_dir(ws):
    return ins.run_dir(ws, "phen-1")
