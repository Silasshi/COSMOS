"""Shared plumbing for the two model-judged filtering steps: the resumable
verdict ledger and the call-with-record loop.

A ledger is append-only JSONL keyed by phen_id; a run can stop at any time
and resume by skipping already-judged rows. Judgements made under a
different prompt version refuse to mix: the step aborts rather than
continue a half-old, half-new ledger.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from cosmos.errors import TransportError
from cosmos.prompts import Prompt
from cosmos.records import write_call_record

from .runner import parse_json_payload, run_model

# Transient transport failures during long unattended runs get a short backoff
# ladder before the run halts; the ledger makes any halt resumable.
TRANSPORT_BACKOFF_S = (60, 300)


def _run_model_with_backoff(system: str, user: str, model: str, json_schema: dict):
    for i, delay in enumerate((*TRANSPORT_BACKOFF_S, None)):
        try:
            return run_model(system, user, model, json_schema=json_schema)
        except TransportError:
            if delay is None:
                raise
            time.sleep(delay)


class MechanicalFailure(RuntimeError):
    """The model output was unusable (bad JSON, schema violation, empty
    required field). Not a kill: the row is re-asked, and repeated failure
    halts the run for the operator."""


def read_ledger(path: Path) -> dict[str, dict]:
    entries: dict[str, dict] = {}
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    entry = json.loads(line)
                    entries[entry["phen_id"]] = entry
    return entries


def append_ledger(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def guard_prompt_version(entries: dict[str, dict], version: str) -> None:
    stale = {e["prompt_version"] for e in entries.values()} - {version}
    if stale:
        raise RuntimeError(
            f"ledger contains judgements from prompt version(s) {sorted(stale)} "
            f"but the current prompt is {version}; clear the layer to re-run"
        )


def judged_call(
    calls_dir: Path,
    step: str,
    prompt: Prompt,
    model: str,
    user: str,
    schema: dict,
    validate,
    phen_id: str,
    mechanical_retries: int = 2,
) -> tuple[dict, dict]:
    """One judged model call with mechanical re-asks. Returns (payload, meta)."""
    last_error: Exception | None = None
    for round_ in range(1, mechanical_retries + 2):
        result = _run_model_with_backoff(prompt.system, user, model, schema)
        record = {
            "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "step": step,
            "model_requested": model,
            "model_actual": result.model_actual,
            "prompt_version": prompt.version,
            "prompt_sha256": prompt.sha256(),
            "input_sha256s": [hashlib.sha256(user.encode("utf-8")).hexdigest()],
            "output_sha256": hashlib.sha256(result.text.encode("utf-8")).hexdigest(),
            "output_text": result.text,
            "response_id": result.response_id,
            "round": round_,
            "phen_id": phen_id,
            "usage": result.usage,
        }
        write_call_record(calls_dir, record)
        try:
            payload = parse_json_payload(result.text)
            validate(payload)
            return payload, {"response_id": result.response_id, "round": round_}
        except (json.JSONDecodeError, MechanicalFailure) as exc:
            last_error = exc
    raise MechanicalFailure(f"{phen_id}: repeated mechanical failures, run halted: {last_error}")
