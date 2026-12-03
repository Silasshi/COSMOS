"""Token counts and list-price cost of model calls."""

from __future__ import annotations

from pathlib import Path

from .io import read_json

DEFAULT_MODEL = "claude-opus-5-5"

# List prices per million tokens, used to turn the token counts the API reports into dollars.
# Cache writes: 5-minute 1.25x and 1-hour 2x the input price. The call record keeps the raw counts,
# so a price change only needs this table.
PRICES = {
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_5m": 5.0, "cache_1h": 8.0, "cache_read": 0.20},
    "claude-opus-5": {"input": 5.0, "output": 25.0, "cache_5m": 6.25, "cache_1h": 10.0, "cache_read": 0.50},
    "claude-sonnet-5": {"input": 2.0, "output": 10.0, "cache_5m": 2.5, "cache_1h": 4.0, "cache_read": 0.20},
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_5m": 2.5, "cache_1h": 4.0, "cache_read": 0.20},
}


def usage_tokens(usage: dict) -> dict:
    """The billable token counts of one Claude call, from the usage block the API returned."""
    cw = usage.get("cache_creation") or {}
    w1h = cw.get("ephemeral_1h_input_tokens")
    w5m = cw.get("ephemeral_5m_input_tokens")
    if w1h is None and w5m is None:
        w5m, w1h = usage.get("cache_creation_input_tokens") or 0, 0
    return {"input": usage.get("input_tokens") or 0, "cache_write_5m": w5m or 0, "cache_write_1h": w1h or 0,
            "cache_read": usage.get("cache_read_input_tokens") or 0, "output": usage.get("output_tokens") or 0,
            "thinking": (usage.get("output_tokens_details") or {}).get("thinking_tokens") or 0}


def usage_cost(tokens: dict, model: str) -> float:
    p = PRICES[model]
    return (tokens["input"] * p["input"] + tokens["cache_write_5m"] * p["cache_5m"] + tokens["cache_write_1h"] * p["cache_1h"]
            + tokens["cache_read"] * p["cache_read"] + tokens["output"] * p["output"]) / 1e6


def usage_summary(calls_dir: Path, original_image: str = "") -> dict:
    """Per step (and reader): model(s), effort(s), prompt version, number of calls, summed tokens
    and cost. With `original image` (the original image's id), only the calls made for that image plus the
    phenomenon-level calls (phenomenon card, expectations, screening) are counted."""
    steps: dict[str, dict] = {}
    for f in sorted(calls_dir.glob("*.json")) if calls_dir.exists() else []:
        rec = read_json(f)
        if rec.get("error") or (original_image and rec.get("original_image") and rec["original_image"] != original_image):
            continue                         # a failed call is on record but has no reply and no tokens
        model = rec.get("model") or rec.get("model_actual") or DEFAULT_MODEL
        tok = rec.get("tokens") or usage_tokens(rec.get("usage") or {})
        cost = rec["cost_usd"] if "cost_usd" in rec else usage_cost(tok, model if model in PRICES else DEFAULT_MODEL)
        key = rec["step"] + (f":{rec['reader']}" if rec.get("reader") else "")
        s = steps.setdefault(key, {"models": [], "efforts": [], "prompt_version": "", "calls": 0,
                                   "tokens": {}, "cost_usd": 0.0})
        for k2, val in (("models", model), ("efforts", rec.get("effort") or "unrecorded")):
            if val not in s[k2]:
                s[k2].append(val)
        s["prompt_version"] = rec.get("prompt_version") or s["prompt_version"]
        s["calls"] += 1
        for k2, v in tok.items():
            s["tokens"][k2] = s["tokens"].get(k2, 0) + (v or 0)
        s["cost_usd"] = round(s["cost_usd"] + (cost or 0.0), 4)
    return steps
