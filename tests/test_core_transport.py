"""The channels and the retry loop around a call."""

import pytest

from cosmos import ask
from cosmos.errors import TransportError
from cosmos.providers import CHANNELS


def test_channels_are_the_three_api_adapters():
    assert set(CHANNELS) == {"openrouter", "anthropic", "openai"}


def test_call_with_waits_retries_a_transport_failure(monkeypatch):
    sleeps = []
    monkeypatch.setattr(ask.time, "sleep", sleeps.append)
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise TransportError("network")
        return {"text": "ok"}

    failures = []
    res = ask.call_with_waits(flaky, "t", on_fail=lambda exc, started: failures.append(type(exc).__name__))
    assert res == {"text": "ok"} and failures == ["TransportError"]
    assert sleeps == [ask.TRANSPORT_WAITS[0]]


def test_the_last_wait_gives_up(monkeypatch):
    monkeypatch.setattr(ask.time, "sleep", lambda s: None)

    def down():
        raise TransportError("network")

    with pytest.raises(TransportError, match="network"):
        ask.call_with_waits(down, "t")


def test_unsupported_image_type_is_not_retried(monkeypatch):
    def call():
        raise TransportError("unsupported image type for x.bmp")

    with pytest.raises(TransportError, match="unsupported"):
        ask.call_with_waits(call, "t")
