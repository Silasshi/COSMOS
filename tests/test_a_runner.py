import pytest

from construction.a_collection import runner
from cosmos.providers import anthropic_api


def test_run_model_sends_the_prompts_unchanged_through_the_anthropic_api(monkeypatch):
    seen = {}

    def fake(system, user, images, **kw):
        seen.update(system=system, user=user, images=images, **kw)
        return {"text": "{}", "response_id": "r1", "model_actual": "claude-opus-5", "usage": {"input_tokens": 3}}

    monkeypatch.setattr(anthropic_api, "call", fake)
    res = runner.run_model("system", "user", "claude-opus-5", json_schema={"type": "object"})
    assert (seen["system"], seen["user"], seen["images"], seen["model"]) == ("system", "user", [], "claude-opus-5")
    assert res == runner.RunResult(text="{}", response_id="r1", model_actual="claude-opus-5", usage={"input_tokens": 3})


def test_plain_json():
    assert runner.parse_json_payload('{"verdict": "admit"}') == {"verdict": "admit"}


def test_fenced_json():
    assert runner.parse_json_payload('```json\n{"verdict": "admit"}\n```') == {"verdict": "admit"}


def test_garbage_raises():
    with pytest.raises(Exception):
        runner.parse_json_payload("I think the answer is admit.")
