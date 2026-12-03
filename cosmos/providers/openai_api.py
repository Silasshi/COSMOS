"""The OpenAI API channel (API key in OPENAI_API_KEY): the Responses API for the evaluated models and
the image-editing endpoint used for construction."""

from __future__ import annotations

import re
from pathlib import Path

from .. import config
from ..errors import TransportError
from ..images import images_b64

API = "https://api.openai.com/v1"
MAX_OUTPUT = 32000          # output tokens a reply may take (reasoning included)
DETAIL = "high"
INSUFFICIENT = re.compile(r"insufficient_\w+")     # the error code of a 429 that is an exhausted balance, not a rate limit

# List prices per million tokens (input, output); the Batch API takes half.
OPENAI_PRICES = {"gpt-6-luna": (0.10, 0.50), "gpt-6.1-sol": (2.0, 10.0)}
# Image generation, USD per million tokens: input text, input image, output image.
USD_PER_MTOK = {"text": 5.0, "image": 8.0, "output": 30.0}


class KeyRefused(RuntimeError):
    """The API refused the key or its credit: every later call would fail the same way, so the run stops."""


def api_key() -> str:
    key = config.secret("OPENAI_API_KEY")
    if not key:
        raise SystemExit("OPENAI_API_KEY is not set in the environment")
    return key


def post(body: dict, timeout_s: float = 900.0) -> dict:
    """One request to the OpenAI Responses API."""
    import httpx

    key = api_key()
    try:
        r = httpx.post(f"{API}/responses", json=body, timeout=timeout_s, headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError as exc:
        raise TransportError(f"openai connection: {exc}"[:800])
    if r.status_code in (401, 403) or (r.status_code == 429 and INSUFFICIENT.search(r.text)):
        raise KeyRefused(f"openai {r.status_code}: {r.text[:500]}")
    if r.status_code != 200:
        raise TransportError(f"openai {r.status_code}: {r.text[:800]}")
    return r.json()


def call(system: str, user: str, images: list[Path], model: str = "", effort: str = "high", max_tokens: int = MAX_OUTPUT,
         json_schema: dict | None = None, **_) -> dict:
    """One call on the OpenAI Responses API: the images first (at the highest detail) and the text after them
    in one user message; no instructions when there is none; the model's reasoning at the given effort, its
    summary kept for the record; sampling at the model's default."""
    content = [{"type": "input_image", "image_url": f"data:{m};base64,{b}", "detail": DETAIL} for m, b in images_b64(images)]
    body = {"model": model, "input": [{"role": "user", "content": content + [{"type": "input_text", "text": user}]}],
            "reasoning": {"effort": effort, "summary": "auto"}, "max_output_tokens": max_tokens}
    if system:
        body["instructions"] = system
    return read_response(post(body), model, batch=False)


def read_response(data: dict, model: str, batch: bool) -> dict:
    """A Responses API reply in the record's terms: the text, the reasoning summary, why it stopped, the tokens
    and what they cost at list price (the Batch API takes half)."""
    text, refusal, summary = [], [], []
    for item in data.get("output") or []:
        if item.get("type") == "message":
            for c in item.get("content") or []:
                if c.get("type") == "output_text":
                    text.append(c.get("text") or "")
                elif c.get("type") == "refusal":
                    refusal.append(c.get("refusal") or "")
        elif item.get("type") == "reasoning":
            summary += [s.get("text", "") for s in item.get("summary") or []]
    incomplete = (data.get("incomplete_details") or {}).get("reason", "")
    stop = "max_tokens" if incomplete == "max_output_tokens" else "refusal" if refusal and not text else (incomplete or "end_turn")
    usage = data.get("usage") or {}
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0) or 0
    tokens = {"input": (usage.get("input_tokens") or 0) - cached, "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": cached,
              "output": usage.get("output_tokens") or 0, "thinking": (usage.get("output_tokens_details") or {}).get("reasoning_tokens", 0) or 0}
    pin, pout = OPENAI_PRICES.get(model, (0.0, 0.0))
    cost = (0.5 if batch else 1.0) * (tokens["input"] * pin + cached * pin * 0.1 + tokens["output"] * pout) / 1e6
    return {"text": "".join(text), "refusal_error": " ".join(refusal), "thinking_summary": "\n".join(summary), "model_actual": data.get("model", ""),
            "response_id": data.get("id", ""), "stop_reason": stop, "usage": usage, "tokens": tokens, "cost_usd": round(cost, 6),
            "billing": "OpenAI API, batch" if batch else "OpenAI API"}


def images_edit(form: dict, base_png: bytes, timeout_s: float = 900.0):
    """One request to the image-editing endpoint: `form` is the request's fields (model, prompt, size,
    quality, n, output_format), `base_png` the image to edit. Returns the HTTP response unread, so
    the caller records its status and headers."""
    import httpx

    return httpx.post(f"{API}/images/edits", data=form, files={"image[]": ("working-base.png", base_png, "image/png")},
                      headers={"Authorization": f"Bearer {api_key()}"}, timeout=timeout_s)


def image_cost(usage: dict | None) -> float:
    """USD of one image call from the tokens OpenAI reports (its response carries no price)."""
    u = usage or {}
    inp = u.get("input_tokens_details") or {}
    text, image = inp.get("text_tokens", 0), inp.get("image_tokens", 0)
    if not inp and u.get("input_tokens"):
        image = u["input_tokens"]                # no split given: count it all at the higher rate
    out = u.get("output_tokens", 0)
    return round((text * USD_PER_MTOK["text"] + image * USD_PER_MTOK["image"] + out * USD_PER_MTOK["output"]) / 1e6, 6)
