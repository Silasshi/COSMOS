"""The nineteen evaluated models, as they were called.

Each entry gives the model's display name, its group, the channel and identifier a call uses, the host an
OpenRouter call is pinned to (no fallback to another host), the reasoning setting and the output cap. A reply
cut off at the cap is posed again with twice the cap. Every call sends no system prompt: the text of the item
is all the model is told, in one user message with the image first.
"""

from __future__ import annotations

SYSTEM = ""                  # no system prompt
MAX_OUTPUT = 32000           # output tokens a reply may take (reasoning included)
EFFORT = "high"

PROPRIETARY, OPEN_SOURCE = "Proprietary models", "Open-source models"


def _model(name: str, group: str, channel: str, identifier: str, host: str = "", reasoning: str = EFFORT, via: dict | None = None) -> dict:
    """via: the identifier on another channel the same model is also called through, {channel: identifier}."""
    return {"name": name, "group": group, "channel": channel, "identifier": identifier, "host": host,
            "reasoning": reasoning, "cap": MAX_OUTPUT, "via": via or {}}


MODELS = {
    "claude-fable-5-2": _model("Claude Fable 5.2", PROPRIETARY, "anthropic", "claude-fable-5-2", "anthropic",
                               via={"openrouter": "anthropic/claude-fable-5.2"}),
    "claude-opus-5-5": _model("Claude Opus 5.5", PROPRIETARY, "anthropic", "claude-opus-5-5", "anthropic",
                              via={"openrouter": "anthropic/claude-opus-5.5"}),
    "claude-haiku-5-5": _model("Claude Haiku 5.5", PROPRIETARY, "anthropic", "claude-haiku-5-5", "anthropic",
                               via={"openrouter": "anthropic/claude-haiku-5.5"}),
    "gpt-6-astra": _model("GPT-6 Astra", PROPRIETARY, "openrouter", "openai/gpt-6-astra", "openai/flex"),
    "gpt-6.1-sol": _model("GPT-6.1 Sol", PROPRIETARY, "openai", "gpt-6.1-sol", "openai",
                          via={"openrouter": "openai/gpt-6.1-sol"}),
    "gpt-6-luna": _model("GPT-6 Luna", PROPRIETARY, "openai", "gpt-6-luna", "openai",
                         via={"openrouter": "openai/gpt-6-luna"}),
    "gemini-4-carbon": _model("Gemini 4 Carbon", PROPRIETARY, "openrouter", "google/gemini-4-carbon", "google-ai-studio/flex"),
    "gemini-4-argon": _model("Gemini 4 Argon", PROPRIETARY, "openrouter", "google/gemini-4-argon", "google-ai-studio/flex"),
    "gemini-3.8-flash": _model("Gemini 3.8 Flash", PROPRIETARY, "openrouter", "google/gemini-3.8-flash", "google-ai-studio/flex"),
    "qwen3.8-max": _model("Qwen3.8 Max", OPEN_SOURCE, "openrouter", "qwen/qwen3.8-max-0902", "alibaba"),
    "qwen3.8-flash": _model("Qwen3.8 Flash", OPEN_SOURCE, "openrouter", "qwen/qwen3.8-flash", "alibaba"),
    "qwen3.8-27b": _model("Qwen3.8-27B", OPEN_SOURCE, "openrouter", "qwen/qwen3.8-27b", "alibaba"),
    "hy4": _model("Hy4", OPEN_SOURCE, "openrouter", "tencent/hy4", "tencent/fp4"),
    "deepseek-v4.1-flash": _model("DeepSeek V4.1 Flash", OPEN_SOURCE, "openrouter", "deepseek/deepseek-v4.1-flash", "alibaba"),
    "kimi-k3": _model("Kimi K3", OPEN_SOURCE, "openrouter", "moonshotai/kimi-k3", "moonshotai"),
    "gemma-4-31b": _model("Gemma 4 31B", OPEN_SOURCE, "openrouter", "google/gemma-4-31b-it", "crusoe/bf16", reasoning="thinking on"),
    "glm-5.3-flash": _model("GLM-5.3-Flash", OPEN_SOURCE, "openrouter", "z-ai/glm-5.3-flash", "z-ai"),
    "minimax-m3.1-flash": _model("MiniMax M3.1 Flash", OPEN_SOURCE, "openrouter", "minimax/minimax-m3.1-flash", "minimax"),
    "mimo-v2.6-flash": _model("MiMo-V2.6-Flash", OPEN_SOURCE, "openrouter", "xiaomi/mimo-v2.6-flash", "xiaomi/fp8"),
}

# The channel and model identifier a call sends for a model; the key may name a channel other than the model's
# own (a model that is also served through OpenRouter).
def endpoint(key: str, channel: str = "") -> tuple[str, str]:
    m = MODELS[key]
    channel = channel or m["channel"]
    if channel == m["channel"]:
        return channel, m["identifier"]
    if channel not in m["via"]:
        raise SystemExit(f"{key} is not served through {channel}; one of {[m['channel'], *m['via']]}")
    return channel, m["via"][channel]


def effort_of(key: str) -> str:
    """The reasoning effort a call asks for; a model without effort levels has its thinking switched on and no level."""
    return EFFORT if MODELS[key]["reasoning"] == EFFORT else ""
