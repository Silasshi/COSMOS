import pytest

from construction.a_collection import common
from construction.a_collection.common import MechanicalFailure, judged_call
from construction.a_collection.runner import RunResult
from cosmos.prompts import Prompt


def _prompt(tmp_path):
    return Prompt(
        path=tmp_path / "p.md", version="v2.0", system="sys", user_template="{{x}}"
    )


def _result(text):
    return RunResult(
        text=text, response_id="sess-1", model_actual="m", usage={"in": 1}
    )


def _validate(payload):
    if payload.get("verdict") != "ok":
        raise MechanicalFailure("bad verdict")


def test_mechanical_retry_then_success(tmp_path, monkeypatch):
    responses = iter(["not json", '{"verdict": "nope"}', '{"verdict": "ok"}'])
    monkeypatch.setattr(common, "run_model", lambda *a, **k: _result(next(responses)))
    payload, meta = judged_call(
        tmp_path / "calls", "step.x", _prompt(tmp_path), "m", "user", {}, _validate, "phen-1"
    )
    assert payload == {"verdict": "ok"}
    assert meta["round"] == 3
    # Every attempt left a call record.
    lines = (tmp_path / "calls" / "calls.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 3


def test_mechanical_failure_halts_after_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "run_model", lambda *a, **k: _result("garbage"))
    with pytest.raises(MechanicalFailure, match="halted"):
        judged_call(
            tmp_path / "calls", "step.x", _prompt(tmp_path), "m", "user", {}, _validate, "phen-1"
        )


def test_transport_errors_get_backoff_then_raise(tmp_path, monkeypatch):
    from cosmos.errors import TransportError

    sleeps = []
    monkeypatch.setattr(common.time, "sleep", lambda s: sleeps.append(s))
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] < 3:
            raise TransportError("blip")
        return _result('{"verdict": "ok"}')

    monkeypatch.setattr(common, "run_model", flaky)
    payload, _ = judged_call(
        tmp_path / "calls", "step.x", _prompt(tmp_path), "m", "user", {}, _validate, "phen-1"
    )
    assert payload == {"verdict": "ok"} and sleeps == list(common.TRANSPORT_BACKOFF_S)

    calls["n"] = -10  # never recovers within the ladder
    monkeypatch.setattr(
        common, "run_model", lambda *a, **k: (_ for _ in ()).throw(TransportError("down"))
    )
    with pytest.raises(TransportError):
        judged_call(
            tmp_path / "calls", "step.x", _prompt(tmp_path), "m", "user", {}, _validate, "phen-1"
        )


def test_prompt_version_guard():
    entries = {"phen-1": {"phen_id": "phen-1", "prompt_version": "v1.9"}}
    with pytest.raises(RuntimeError, match="v1.9"):
        common.guard_prompt_version(entries, "v2.0")
    common.guard_prompt_version(entries, "v1.9")
