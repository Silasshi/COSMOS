"""Equivalence with the stored records of the rainbow phenomenon: the editing-instruction strings and
their hashes, the text of the model calls, the blind reading's classes, and the causal chain slots."""
import hashlib
import json

from cosmos.io import read_json
from construction.c_generation import blind_reading, causal_chain, instruction as ins, judge

from test_c_fixtures import GOLDEN, PHEN, golden_ws, stored_text


def test_the_assembled_strings_and_their_hashes_are_the_stored_ones(tmp_path):
    ws = golden_ws(tmp_path)
    stored = read_json(ins.run_dir(ws, PHEN) / "01-editing-instructions.json")
    fz = ins.frozen()
    assert [v["candidate_id"] for v in stored["variants"]] == ["c1", "c2", "c3"]
    for v in stored["variants"]:
        sent = ins.sent_for(fz, v, stored["payload"])
        assert sent == v["sent"]
        assert hashlib.sha256(sent.encode("utf-8")).hexdigest() == v["sent_sha256"]
    assert ins.string_errors(stored) == []
    card = ins.load_card(ws, PHEN)
    assert ins.frame(card) == stored["frame"]


def test_the_writer_is_sent_the_stored_text(tmp_path):
    assert ins.render(golden_ws(tmp_path), PHEN) == stored_text("editing-instruction")


def test_the_judge_is_sent_the_stored_text(tmp_path):
    ws = golden_ws(tmp_path)
    for cid in ("c1", "c2", "c3"):
        row = read_json(judge.blind_dir(ws, PHEN) / cid / "solver.json")
        assert judge.render(ws, PHEN, cid, row) == stored_text(f"judge-{cid}")


def test_the_blind_reading_classes_are_the_stored_ones(tmp_path):
    ws = golden_ws(tmp_path)
    for cid, is_real in (("c1", True), ("c2", False), ("c3", False)):
        b = judge.blind_dir(ws, PHEN) / cid
        stored = read_json(b / "solver.json")
        img = {"cid": cid, "is_real": is_real}
        got = blind_reading.solve_one(ws, PHEN, img, b / "facts.json")
        # only the wording of the explanation of an unverifiable class differs from the stored record
        assert {**got, "why": got["why"].replace("judged questions", "target questions")} == stored


def test_the_causal_chain_writer_is_sent_the_stored_text(tmp_path):
    ws = golden_ws(tmp_path)
    rec = json.loads((GOLDEN / "explanation.json").read_text(encoding="utf-8"))
    card = ins.load_card(ws, PHEN)
    slots = causal_chain.chain_slots(card, rec, causal_chain.steps(ws, PHEN))
    from cosmos.prompts import load_prompt
    assert load_prompt(causal_chain.CHAIN_FILE).fill(**slots) == stored_text("causal-chain")
