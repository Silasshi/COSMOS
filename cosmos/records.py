"""Model-call provenance records and the small shared record helpers.

Every model call leaves one JSON record; a record missing any required
field is a mechanical failure (ValueError), never a warning. Records are
append-only and are never deleted: the reproducibility claim of this
pipeline is complete provenance, not bit-identical replay (current Claude
models expose no sampling controls).
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

from . import config
from .errors import TransportError
from .io import iso, stamp, write_json
from .usage import DEFAULT_MODEL

# Steps that run cells in parallel write records from several threads; the
# shared index file must not interleave two records.
_WRITE_LOCK = threading.Lock()

REQUIRED_FIELDS = (
    "timestamp_utc",
    "step",
    "model_requested",
    "model_actual",
    "prompt_version",
    "prompt_sha256",
    "input_sha256s",
    "output_sha256",
    "output_text",
    "response_id",
    "round",
)

def write_call_record(calls_dir: Path, record: dict) -> Path:
    for field in REQUIRED_FIELDS:
        value = record.get(field)
        if value is None or value == "" or value == []:
            raise ValueError(f"call record missing required field: {field}")
    step_dir = calls_dir / record["step"]
    step_dir.mkdir(parents=True, exist_ok=True)
    stamp_ = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    path = step_dir / f"call-{stamp_}-{record['prompt_sha256'][:12]}-{record['response_id'][:8]}.json"
    with _WRITE_LOCK:
        path.write_text(
            json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n"
        )
        index = calls_dir / "calls.jsonl"
        with index.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return path


def run_by() -> dict:
    """Who ran a step and under which version of this code."""
    return {"tool": "", "pipeline_commit": config.commit(), "frozen": ""}


def call_record(base: dict, res: dict, text_in: str, images: list[Path], t0: float) -> dict:
    """The record of one answered call: what the step said before the call (`base`), the channel's
    reply, and what was sent."""
    return {
        **base, "model_actual": res["model_actual"],
        "response_id": res["response_id"], "usage": res["usage"],
        "tokens": res.get("tokens"), "cost_usd": res.get("cost_usd"), "billing": res.get("billing", ""),
        "started": iso(t0), "finished": iso(time.time()),
        "seconds": round(time.time() - t0, 1), "images": [p.name for p in images],
        "user_text": text_in, "output_text": res["text"],
    }


def failed_record(base: dict, exc: TransportError, started: float, text_in: str, images: list[Path]) -> dict:
    """Every failed try is on record too: what was sent, why it failed, what the channel said."""
    return {
        **base, "error": str(exc)[:2000], "error_kind": "transport",
        "started": iso(started), "finished": iso(time.time()), "seconds": round(time.time() - started, 1),
        "images": [p.name for p in images], "user_text": text_in, "output_text": "", "cost_usd": 0.0}


def record_call(calls_dir: Path, step: str, res: dict, effort: str, **extra) -> None:
    """Store one model call made outside ask() (the helper tools write the same record)."""
    rec = {"step": step, "model": extra.pop("model", DEFAULT_MODEL), "effort": effort, "model_actual": res["model_actual"],
           "response_id": res["response_id"], "usage": res["usage"], "tokens": res.get("tokens"),
           "cost_usd": res.get("cost_usd"), "billing": res.get("billing", ""), **extra}
    write_json(calls_dir / f"{step}-{stamp()}-{uuid.uuid4().hex[:6]}.json", rec)


def append_event(ws: Path, phen_id: str, event: dict) -> None:
    """Append one hand-made intervention (who, when, what, why) to the phenomenon's events.jsonl."""
    from .paths import Workspace

    f = Workspace(ws).events(phen_id)
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")
