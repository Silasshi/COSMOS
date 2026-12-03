"""The Anthropic API channel (API key in ANTHROPIC_API_KEY).

The request is built here and nothing else is added to it: no system overhead beyond the system
prompt the caller gives, if any.
"""

from __future__ import annotations

from pathlib import Path

from .. import config
from ..errors import TransportError
from ..images import images_b64

MAX_OUTPUT = 32000          # output tokens a reply may take (reasoning included)

# List prices per million tokens (input, output); the Batch API takes half.
ANTHROPIC_PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}


def client():
    """The SDK client with the key from the environment. The address is pinned: the SDK otherwise
    takes ANTHROPIC_BASE_URL from the environment, and a shell that routes its own Claude client
    through a proxy would send this key there."""
    import anthropic

    key = config.secret("ANTHROPIC_API_KEY")
    if not key:
        raise SystemExit("ANTHROPIC_API_KEY is not set in the environment")
    return anthropic.Anthropic(api_key=key, base_url="https://api.anthropic.com", max_retries=4)


def params(system: str, user: str, images: list[Path], model: str, effort: str, max_tokens: int) -> dict:
    """One Messages request: the images first and the text after them in one user message; no system
    prompt when there is none; the model's adaptive thinking at the given effort, its summary kept for the
    record; no fallback to another model, so a refusal is the model's own; sampling at the model's default."""
    content = [{"type": "image", "source": {"type": "base64", "media_type": m, "data": b}} for m, b in images_b64(images)]
    out = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": content + [{"type": "text", "text": user}]}],
           "thinking": {"type": "adaptive", "display": "summarized"}, "output_config": {"effort": effort}}
    if system:
        out["system"] = system
    return out


def read_message(msg, model: str, batch: bool) -> dict:
    """A Messages reply in the record's terms: the text, the thinking summary, why it stopped, the tokens
    and what they cost at list price."""
    usage = msg.usage
    tokens = {"input": usage.input_tokens or 0, "cache_write_5m": usage.cache_creation_input_tokens or 0, "cache_write_1h": 0,
              "cache_read": usage.cache_read_input_tokens or 0, "output": usage.output_tokens or 0, "thinking": 0}
    pin, pout = ANTHROPIC_PRICES[model]
    cost = (0.5 if batch else 1.0) * (tokens["input"] * pin + tokens["cache_write_5m"] * pin * 1.25 + tokens["cache_read"] * pin * 0.1
                                      + tokens["output"] * pout) / 1e6
    details = getattr(msg, "stop_details", None)
    return {"text": "".join(b.text for b in msg.content if b.type == "text"),
            "thinking_summary": "\n".join(getattr(b, "thinking", "") or "" for b in msg.content if b.type == "thinking"),
            "model_actual": msg.model, "response_id": msg.id, "stop_reason": msg.stop_reason or "",
            "stop_details": details.model_dump() if details is not None else None, "usage": usage.model_dump(), "tokens": tokens,
            "cost_usd": round(cost, 6), "billing": "Anthropic API, batch" if batch else "Anthropic API"}


def call(system: str, user: str, images: list[Path], model: str = "", effort: str = "high", max_tokens: int = MAX_OUTPUT,
         json_schema: dict | None = None, **_) -> dict:
    """One call on the Anthropic API, streamed (a long reply would outlast a plain request)."""
    import anthropic

    try:
        with client().messages.stream(**params(system, user, images, model, effort, max_tokens)) as stream:
            msg = stream.get_final_message()
    except anthropic.APIStatusError as exc:
        raise TransportError(f"anthropic {exc.status_code}: {exc.message}"[:800])
    except anthropic.APIConnectionError as exc:
        raise TransportError(f"anthropic connection: {exc}"[:800])
    return read_message(msg, model, batch=False)
