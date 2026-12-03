"""The OpenRouter call: the pinned host, the output cap, reasoning for models without effort levels, the finish reason."""

import pytest

from cosmos.providers import openrouter


class Reply:
    status_code = 200
    text = ""

    def json(self):
        return {"choices": [{"message": {"content": "<answer>A</answer>"}, "finish_reason": "length"}], "model": "m", "id": "r1",
                "usage": {"prompt_tokens": 3, "completion_tokens": 4, "cost": 0.5}}


@pytest.fixture
def posted(monkeypatch):
    seen = {}
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")

    def post(url, json, timeout, headers):
        seen["body"] = json
        return Reply()
    monkeypatch.setattr(openrouter.httpx, "post", post)
    return seen


def test_the_call_is_pinned_to_the_given_hosts_with_no_fallback(posted):
    openrouter.call("s", "u", [], model="qwen/x", effort="high", host=["alibaba"], max_tokens=100)
    body = posted["body"]
    assert body["provider"] == {"allow_fallbacks": False, "require_parameters": True, "only": ["alibaba"]}
    assert body["max_tokens"] == 100 and body["reasoning"] == {"effort": "high"}


def test_a_host_given_as_one_slug_is_a_list_of_one(posted):
    openrouter.call("s", "u", [], model="qwen/x", host="alibaba")
    assert posted["body"]["provider"]["only"] == ["alibaba"]


def test_a_model_without_effort_levels_has_reasoning_switched_on(posted):
    openrouter.call("s", "u", [], model="google/gemma", effort="")
    assert posted["body"]["reasoning"] == {"enabled": True} and "max_tokens" not in posted["body"]


def test_the_finish_reason_is_returned(posted):
    res = openrouter.call("s", "u", [], model="qwen/x", effort="high")
    assert res["finish_reason"] == "length" and res["text"] == "<answer>A</answer>" and res["tokens"]["output"] == 4
