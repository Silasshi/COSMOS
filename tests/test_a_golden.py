"""Equivalence with stored records of the phenomenon collection steps (the rainbow phenomenon)."""

import hashlib
import json
from pathlib import Path

from construction.a_collection import domain_filtering, law_pairing
from construction.a_collection.runner import RunResult
from cosmos import config, csvio
from cosmos.canonical import canonical
from cosmos.paths import A_COLLECTION_PROMPTS
from cosmos.prompts import load_prompt
from test_a_fakes import FakeWiki

GOLDEN = Path(__file__).parent / "golden" / "a"


def _load(name: str) -> dict:
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_domain_filtering_user_text_is_byte_identical():
    page, row, record = _load("rainbow-page.json"), _load("rainbow-admitted-row.json"), _load("rainbow-domain-filtering-call.json")
    prompt = load_prompt(A_COLLECTION_PROMPTS / domain_filtering.PROMPT_FILE)
    user = prompt.fill(title=row["title"], url=row["url"], page_text=canonical(page["text"]))
    assert _sha(user) == record["input_sha256s"][0]


def test_law_pairing_user_text_is_byte_identical():
    page, row, record = _load("rainbow-page.json"), _load("rainbow-admitted-row.json"), _load("rainbow-law-pairing-call.json")
    prompt = load_prompt(A_COLLECTION_PROMPTS / law_pairing.PROMPT_FILE)
    user = prompt.fill(title=row["title"], url=row["url"], discipline=row["discipline"],
                       page_text=canonical(page["text"]), gate_feedback="")
    assert _sha(user) == record["input_sha256s"][0]


def test_law_pairing_reproduces_the_stored_pair_row(tmp_path, monkeypatch):
    page, row = _load("rainbow-page.json"), _load("rainbow-admitted-row.json")
    record, stored = _load("rainbow-law-pairing-call.json"), _load("rainbow-pair-row.json")
    csvio.freeze_layer(config.layer_dir(tmp_path, "02-domain-filtering"), domain_filtering.ADMIT_COLUMNS, [row], {})

    users = []

    def stored_reply(system, user, model, json_schema=None):
        users.append(user)
        return RunResult(text=record["output_text"], response_id=record["response_id"],
                         model_actual=record["model_actual"], usage=record["usage"])

    monkeypatch.setattr("construction.a_collection.common.run_model", stored_reply)
    client = FakeWiki(pages={row["title"]: page["text"]})
    assert law_pairing.run(tmp_path, client, A_COLLECTION_PROMPTS) == {"judged": 1, "remaining": 0}
    assert _sha(users[0]) == record["input_sha256s"][0]
    law_pairing.finalize(tmp_path)
    (written,) = csvio.read_csv(tmp_path / "data-filtering" / "pair.csv")
    assert written == stored
