"""The OpenRouter channel (API key in OPENROUTER_API_KEY)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from .. import config
from ..errors import TransportError
from ..images import images_b64

URL = "https://openrouter.ai/api/v1/chat/completions"
# Official providers only; no fallback.
PROVIDERS = {"google/": ["google-ai-studio", "google-vertex"]}


def call(system: str, user: str, images: list[Path], model: str, effort: str = "",
         timeout_s: float = 600.0, json_schema: dict | None = None, max_tokens: int | None = None,
         host: list[str] | str | None = None, **_) -> dict:
    """One OpenRouter chat call, pinned to `host` (provider slugs; default: the model's official providers) with
    no fallback and only to providers that honour every parameter (strict JSON schema included). A model without
    effort levels (effort "") has its reasoning switched on; `max_tokens` caps the reply."""
    key = config.secret("OPENROUTER_API_KEY")
    if not key:
        raise TransportError("OPENROUTER_API_KEY is not set in the environment")
    content = [{"type": "image_url", "image_url": {"url": f"data:{m};base64,{b}"}} for m, b in images_b64(images)]
    content.append({"type": "text", "text": user})
    only = [host] if isinstance(host, str) and host else list(host) if host else         next((v for k, v in PROVIDERS.items() if model.startswith(k)), None)
    body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
            "provider": {"allow_fallbacks": False, "require_parameters": True, **({"only": only} if only else {})},
            "usage": {"include": True}}
    if json_schema is not None:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": json_schema}}
    if max_tokens:
        body["max_tokens"] = max_tokens
    body["reasoning"] = {"effort": effort} if effort else {"enabled": True}
    try:
        r = httpx.post(URL, json=body, timeout=timeout_s,
                       headers={"Authorization": f"Bearer {key}", "X-Title": "COSMOS"})
    except httpx.HTTPError as exc:
        raise TransportError(f"openrouter request failed: {exc!r}")
    if r.status_code != 200:
        raise TransportError(f"openrouter HTTP {r.status_code}: {r.text[:800]}")
    data = r.json()
    try:
        choice = data["choices"][0]
        text = choice["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise TransportError(f"openrouter reply has no content: {json.dumps(data)[:800]}")
    usage = data.get("usage") or {}
    tok = {"input": usage.get("prompt_tokens") or 0, "cache_write_5m": 0, "cache_write_1h": 0,
           "cache_read": (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
           "output": usage.get("completion_tokens") or 0,
           "thinking": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0}
    return {"text": text, "model_actual": data.get("model", ""), "response_id": data.get("id", ""), "usage": usage,
            "tokens": tok, "cost_usd": float(usage.get("cost") or 0.0), "billing": "openrouter",
            "provider": data.get("provider", ""), "finish_reason": choice.get("finish_reason") or ""}
