import json

import pytest

from cosmos.errors import TransportError
from cosmos.records import append_event, failed_record, write_call_record


def full_record():
    return {
        "timestamp_utc": "2026-08-31T00:00:00Z",
        "step": "data-filtering.domain-filtering",
        "model_requested": "claude-sonnet-5",
        "model_actual": "claude-sonnet-5",
        "prompt_version": "v2.0",
        "prompt_sha256": "a" * 64,
        "input_sha256s": ["b" * 64],
        "output_sha256": "c" * 64,
        "output_text": '{"verdict": "admit"}',
        "response_id": "sess-123",
        "round": 1,
    }


def test_missing_field_is_value_error(tmp_path):
    record = full_record()
    del record["response_id"]
    with pytest.raises(ValueError, match="response_id"):
        write_call_record(tmp_path, record)


def test_empty_field_is_value_error(tmp_path):
    record = full_record()
    record["input_sha256s"] = []
    with pytest.raises(ValueError, match="input_sha256s"):
        write_call_record(tmp_path, record)


def test_writes_file_and_index_line(tmp_path):
    path = write_call_record(tmp_path, full_record())
    assert path.exists() and path.parent.name == "data-filtering.domain-filtering"
    lines = (tmp_path / "calls.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["response_id"] == "sess-123"


def test_failed_record_kinds(tmp_path):
    base = {"step": "s"}
    rec = failed_record(base, TransportError("boom"), 0.0, "text", [tmp_path / "a.jpg"])
    assert rec["error_kind"] == "transport" and rec["images"] == ["a.jpg"]


def test_append_event_writes_jsonl(tmp_path):
    append_event(tmp_path, "phen-1", {"who": "x", "event": "hold"})
    append_event(tmp_path, "phen-1", {"who": "y", "event": "accept"})
    f = tmp_path / "scene-design" / "runs" / "phen-1" / "events.jsonl"
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
    assert [r["event"] for r in rows] == ["hold", "accept"]
