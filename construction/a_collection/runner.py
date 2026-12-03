"""The model transport of the collection steps: one call is one request on the Anthropic API, the
system prompt and the user message exactly as given."""

from __future__ import annotations

import json
from dataclasses import dataclass

from cosmos.providers import anthropic_api

EFFORT = "medium"


@dataclass(frozen=True)
class RunResult:
    text: str
    response_id: str
    model_actual: str
    usage: dict


def run_model(
    system: str,
    user: str,
    model: str,
    json_schema: dict | None = None,
) -> RunResult:
    res = anthropic_api.call(system, user, [], model=model, effort=EFFORT, json_schema=json_schema)
    return RunResult(text=res["text"], response_id=res["response_id"], model_actual=res["model_actual"],
                     usage=res["usage"])


def parse_json_payload(text: str) -> dict:
    """Parse a model response that must be a single JSON object; tolerates a
    surrounding markdown fence, nothing else."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[1] if "\n" in stripped else ""
        if stripped.rstrip().endswith("```"):
            stripped = stripped.rstrip()[: -len("```")]
    return json.loads(stripped)
