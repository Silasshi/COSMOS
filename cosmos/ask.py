"""One model step: fill the prompt, call a channel, parse, check, and re-ask on check errors.

A call that fails for reasons outside the model (the network, the API refusing to serve it) waits and
is tried again without using one of the MAX_ATTEMPTS, which are for answers that fail the checks.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from . import records
from .errors import TransportError  # noqa: F401  (re-exported)
from .io import stamp, write_json
from .prompts import load_prompt
from .schema import SCHEMAS, fit_schema, parse_json_object
from .usage import DEFAULT_MODEL

MAX_ATTEMPTS = 3

# A step's model and reasoning effort, when the call names neither (a step registers its own).
STEP_MODEL: dict[str, str] = {}
STEP_EFFORT: dict[str, str] = {}
DEFAULT_EFFORT = "high"

# Seconds to wait before each new try of a call that failed outside the model.
TRANSPORT_WAITS = (30, 120, 300, 900, 1800)

run_by = records.run_by


def call_with_waits(call, label: str, *args, on_fail=None, **kwargs) -> dict:
    """call(*args, **kwargs), tried again after TRANSPORT_WAITS when it fails outside the model.
    `on_fail(exc, started)` is told of every failed try."""
    waits, wait = list(TRANSPORT_WAITS), 0
    while True:
        if wait:
            print(f"  [{label}] the call failed outside the model; trying again in {wait}s")
            time.sleep(wait)
        started = time.time()
        try:
            return call(*args, **kwargs)
        except TransportError as exc:
            if str(exc).startswith("unsupported image type"):
                raise
            if on_fail:
                on_fail(exc, started)
            print(f"  [{label}] transport: {str(exc)[:200]}")
            if not waits:
                raise
            wait = waits.pop(0)


def transport_failed(errors: list[str]) -> bool:
    """The step's call failed outside the model after every wait: no answer to judge, nothing to keep."""
    return bool(errors) and str(errors[0]).startswith("transport:")


def ask(step_dir: Path, step: str, prompt_file: Path, slots: dict, images: list[Path], check,
        reader: dict | None = None, template: str = "User Template", schema: str = "", original_image: str = "",
        tag: str = "") -> tuple[dict, list[str]]:
    """Fill, call, parse, check; on check errors re-ask with the errors attached, up to
    MAX_ATTEMPTS. Returns (payload, remaining check errors); remaining errors after the last
    attempt mean mechanical-unresolved. `reader` picks the channel, model and effort (a reader of
    the reading step, or a step's own setting such as the screening one; default: the Anthropic API
    with this step's model and effort); `schema` names the reply schema (default: the step);
    `original image` is the id of the original image the call is for."""
    from .providers import CHANNELS

    prompt = load_prompt(prompt_file, template)
    user = prompt.fill(**slots)
    calls_dir = step_dir / "calls"
    channel = (reader or {}).get("channel", "anthropic")
    model = (reader or {}).get("model", STEP_MODEL.get(step, DEFAULT_MODEL))
    effort = (reader or {}).get("effort", STEP_EFFORT.get(step, DEFAULT_EFFORT)) if reader else STEP_EFFORT.get(step, DEFAULT_EFFORT)
    call = CHANNELS[channel]
    label = f"{step}{'/' + reader['id'] if (reader or {}).get('id') else ''}"
    payload, errors = {}, ["no answer"]
    for attempt in range(1, MAX_ATTEMPTS + 1):
        text_in = user if attempt == 1 else (
            user + "\n\nYour previous answer failed these machine gates:\n"
            + "\n".join(f"- {e}" for e in errors)
            + "\n\nReply again with one corrected JSON object and nothing else."
        )
        base = {
            "step": step, "reader": (reader or {}).get("id", ""), "original_image": original_image, "tag": tag, "attempt": attempt,
            "prompt_file": prompt_file.name, "prompt_template": template, "prompt_version": prompt.version,
            "prompt_sha256": prompt.sha256(), "channel": channel, "model": model, "effort": effort, "run_by": run_by(),
        }

        def failed(exc: TransportError, started: float, base=base, text_in=text_in, attempt=attempt) -> None:
            write_json(calls_dir / f"{step}-{stamp()}-{uuid.uuid4().hex[:6]}-a{attempt}-failed.json",
                       records.failed_record(base, exc, started, text_in, images))

        t0 = time.time()
        try:
            res = call_with_waits(call, label, prompt.system, text_in, images, on_fail=failed,
                                  model=model, effort=effort, json_schema=SCHEMAS.get(schema or step))
        except TransportError as exc:
            errors = [f"transport: {exc}"]
            print(f"  [{label}] attempt {attempt}: {errors[0][:200]}; giving up after the waits")
            break
        record = records.call_record(base, res, text_in, images, t0)
        write_json(calls_dir / f"{step}-{stamp()}-{uuid.uuid4().hex[:6]}-a{attempt}.json", record)
        try:
            payload = parse_json_object(res["text"])
        except ValueError as exc:                # json.JSONDecodeError is a ValueError
            errors = [f"reply is not a single JSON object: {exc}"]
            print(f"  [{step}] attempt {attempt}: {errors[0]}")
            continue
        payload, errors = fit_schema(payload, SCHEMAS[schema or step]) if (schema or step) in SCHEMAS else (payload, [])
        errors = errors or check(payload)
        print(f"  [{label}] attempt {attempt}: {len(errors)} check error(s), {record['seconds']}s")
        if not errors:
            break
    if errors:
        print(f"  [{step}] mechanical-unresolved after {MAX_ATTEMPTS} attempts")
    return payload, errors
