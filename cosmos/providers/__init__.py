"""Model channels. Every adapter exposes the same call protocol:

    call(system, user, images, model, effort, json_schema=None, **kw) -> dict

and returns `text`, `model_actual`, `response_id`, `usage`, `tokens`, `cost_usd`, `billing` (and,
where the channel reports them, `stop_reason`, `thinking_summary`, ...). A failure outside the model
is a `TransportError`.

Every channel is an API that receives exactly the request built here: anthropic for Claude models,
openai for OpenAI models, openrouter for the others.
"""

from . import anthropic_api, openai_api, openrouter  # noqa: F401

CHANNELS = {
    "openrouter": openrouter.call,
    "anthropic": anthropic_api.call,
    "openai": openai_api.call,
}


def call(channel: str, system: str, user: str, images, model: str, effort: str = "", json_schema=None, **kw) -> dict:
    """One call on the named channel."""
    return CHANNELS[channel](system, user, images, model=model, effort=effort, json_schema=json_schema, **kw)
