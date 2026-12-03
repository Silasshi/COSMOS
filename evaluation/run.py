"""Run one model over the units of a setting: one fresh call per unit, the image first and the text after it in one
user message, no system prompt, no tools, the model's high reasoning effort. Every call is on record with the text it
sent and that text's hash.

A record is one JSON file, <root>/records/<setting>/<model>/<cell>/<unit id>.json, holding what was sent and what came
back (`output_text`, the stop reason, the tokens and the cost at list price). A unit with a reply on record is not
asked again; with retry, a unit whose call failed or whose reply was cut off at the cap is asked again with twice the
cap. A reply the API refused to give is the model's own outcome and is kept as a reply.

Through the Anthropic Message Batches API (batch, Claude models on the Anthropic channel) the requests go in batches
under the size limit at half price; each batch and the units it holds are written to batches.json before anything
else, and run again, the batches already submitted are collected before anything new is submitted.
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from cosmos import config, providers
from cosmos.ask import call_with_waits
from cosmos.errors import TransportError
from cosmos.io import iso, read_json, read_json_or_none, retire, sha256_bytes, sha256_text, stamp, write_json
from cosmos.providers import anthropic_api
from cosmos.release import load_packages

from . import models as M
from . import units as U
from .settings import cells as C

API_REFUSAL = re.compile(r"\brefusal\b", re.IGNORECASE)   # a channel error that is the API refusing, not the call failing
BATCH_MAX_BYTES = 200 * 1024 * 1024        # the API takes 256 MB per batch
BATCH_POLL_S = 60.0


def record_path(root: Path, setting: str, model: str, cell: str, unit_id: str) -> Path:
    return root / "records" / setting / model / cell / f"{unit_id}.json"


def answering(fn):
    """The channel's call, with an API refusal kept as the model's reply: a refusal is an outcome to score, not a
    failure to wait out and run again."""
    def call(system, user, images, **kw):
        try:
            return fn(system, user, images, **kw)
        except TransportError as exc:
            if not API_REFUSAL.search(str(exc)):
                raise
            return {"text": "", "stop_reason": "refusal", "refusal_error": str(exc)[:2000], "model_actual": "", "response_id": "",
                    "usage": {}}
    return call


def truncated(rec: dict) -> bool:
    return rec.get("stop_reason") == "max_tokens" or rec.get("finish_reason") == "length"


def needs_call(rec: dict | None, retry: bool) -> bool:
    if rec is None:
        return True
    return retry and (bool(rec.get("error")) or truncated(rec))


def sent_images(ws: Path, root: Path, unit: dict) -> tuple[list[Path], dict]:
    if sha256_text(unit["text"]) != unit["text_sha256"]:
        raise SystemExit(f"{unit['unit_id']}: the text to send is not the unit's text")
    if not unit["image"]:
        return [], {}
    path, sent = U.jpeg_copy(ws, unit["image"], root)
    return [path], sent


def base_record(root: Path, run: dict, unit: dict, max_output: int, sent: dict) -> dict:
    """What every record of a unit says before the reply; an earlier record of the unit moves to attempts/<its number>/
    first, so nothing is overwritten."""
    m = M.MODELS[run["model"]]
    channel, identifier = M.endpoint(run["model"], run["channel"])
    path = record_path(root, run["setting"], run["model"], run["cell"], unit["unit_id"])
    earlier = read_json_or_none(path)
    attempt = (earlier or {}).get("attempt", 0) + 1
    if earlier is not None:
        into = path.parent / "attempts" / str(attempt - 1)
        into.mkdir(parents=True, exist_ok=True)
        retire(path.parent, path.name, into=into)
    return {"setting": run["setting"], "cell": run["cell"], "unit_id": unit["unit_id"], "phen_id": unit["phen_id"],
            "phenomenon_name_id": unit["phenomenon_name_id"], "question": unit["question"], "candidate_id": unit["candidate_id"],
            "attempt": attempt, "model_key": run["model"], "channel": channel, "model": identifier,
            "effort": M.effort_of(run["model"]), "host": m["host"] if channel == "openrouter" else "", "system_prompt": M.SYSTEM,
            "max_output_tokens": max_output, "image": {**unit["image"], **sent} if unit["image"] else None,
            "text_sha256": sha256_text(unit["text"]), "user_text": unit["text"], "manifest_sha256": run["manifest_sha256"],
            "code_version": config.commit()}


def reply_record(base: dict, res: dict, t0: float) -> dict:
    return {**base, "error": "", "model_actual": res.get("model_actual", ""), "response_id": res.get("response_id", ""),
            "stop_reason": res.get("stop_reason", ""), "stop_details": res.get("stop_details"),
            "finish_reason": res.get("finish_reason", ""), "refusal_error": res.get("refusal_error", ""),
            "usage": res.get("usage") or {}, "tokens": res.get("tokens"), "cost_usd": res.get("cost_usd"),
            "billing": res.get("billing", ""), "started": iso(t0), "finished": iso(time.time()),
            "seconds": round(time.time() - t0, 1), "output_text": res.get("text", ""), "thinking_summary": res.get("thinking_summary", "")}


def error_record(base: dict, error: str, kind: str, t0: float, info: dict | None = None) -> dict:
    return {**base, "error": error[:2000], "error_kind": kind, "info": info or {}, "started": iso(t0), "finished": iso(time.time()),
            "seconds": round(time.time() - t0, 1), "output_text": ""}


def ask_unit(ws: Path, root: Path, run: dict, unit: dict, max_output: int) -> dict:
    images, sent = sent_images(ws, root, unit)
    return ask_with(root, run, unit, images, sent, max_output)


def ask_with(root: Path, run: dict, unit: dict, images: list[Path], sent: dict, max_output: int, extra: dict | None = None) -> dict:
    """One call of a unit with the images given, on record; extra: fields the record carries besides the usual ones."""
    m = M.MODELS[run["model"]]
    base = {**base_record(root, run, unit, max_output, sent), **(extra or {})}
    kw = {"model": base["model"], "effort": base["effort"], "max_tokens": max_output}
    if base["channel"] == "openrouter" and m["host"]:
        kw["host"] = m["host"]
    t0 = time.time()
    try:
        res = call_with_waits(answering(partial(providers.call, base["channel"])), f"{run['model']}:{unit['unit_id']}",
                              M.SYSTEM, unit["text"], images, **kw)
    except TransportError as exc:
        rec = error_record(base, str(exc), "transport", t0)
    else:
        rec = reply_record(base, res, t0)
    write_json(record_path(root, run["setting"], run["model"], run["cell"], unit["unit_id"]), rec)
    return rec


# ---------------------------------------------------------------- the Anthropic batches


def batches_file(root: Path, setting: str, model: str) -> Path:
    return root / "records" / setting / model / "batches.json"


def custom_id(cell: str, unit_id: str) -> str:
    return sha256_text(f"{cell}|{unit_id}")[:40]    # the Batch API takes 64 characters at most


def run_batches(ws: Path, root: Path, run: dict, todo: list[dict], by_unit: dict[str, dict], max_output: int, wait: bool = True) -> list[dict]:
    """The units through the Message Batches API at half price: submitted in batches under the size limit, then every
    batch not yet collected is polled until it ends and its results are written as the units' records. Without wait, it
    collects what has ended and returns, leaving the rest for a later run."""
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    client = anthropic_api.client()
    channel, identifier = M.endpoint(run["model"], "anthropic")
    book_file = batches_file(root, run["setting"], run["model"])
    book = read_json_or_none(book_file) or {}
    pending = {u for b in book.values() if not b["collected"] for u in b["units"].values()}
    chunk, size = [], 0

    def submit():
        nonlocal chunk, size
        if chunk:
            batch = client.messages.batches.create(requests=[Request(custom_id=c, params=MessageCreateParamsNonStreaming(**p)) for c, p, _ in chunk])
            book[batch.id] = {"units": {c: u for c, _, u in chunk}, "submitted": stamp(), "max_output": max_output, "collected": False}
            write_json(book_file, book)
            print(f"  batch {batch.id}: {len(chunk)} units submitted", flush=True)
        chunk, size = [], 0

    for u in [u for u in todo if u["unit_id"] not in pending]:
        images, _ = sent_images(ws, root, u)
        params = anthropic_api.params(M.SYSTEM, u["text"], images, identifier, M.effort_of(run["model"]), max_output)
        n = len(json.dumps(params))
        if chunk and size + n > BATCH_MAX_BYTES:
            submit()
        chunk.append((custom_id(run["cell"], u["unit_id"]), params, u["unit_id"]))
        size += n
    submit()
    recs = []
    while any(not b["collected"] for b in book.values()):
        for bid, b in book.items():
            if b["collected"] or client.messages.batches.retrieve(bid).processing_status != "ended":
                continue
            for result in client.messages.batches.results(bid):
                unit = by_unit[b["units"][result.custom_id]]
                t0 = time.time()
                base = base_record(root, run, unit, b["max_output"], sent_images(ws, root, unit)[1])
                kind = result.result.type
                rec = (reply_record(base, anthropic_api.read_message(result.result.message, identifier, batch=True), t0) if kind == "succeeded" else
                       error_record(base, f"batch result {kind}: {getattr(result.result, 'error', '')}", "transport", t0, {"batch": bid}))
                write_json(record_path(root, run["setting"], run["model"], run["cell"], unit["unit_id"]), {**rec, "batch_id": bid})
                recs.append(rec)
            b["collected"], b["collected_at"] = True, stamp()
            write_json(book_file, book)
            print(f"  batch {bid}: collected", flush=True)
        if not wait:
            break
        if any(not b["collected"] for b in book.values()):
            time.sleep(BATCH_POLL_S)
    return recs


# ---------------------------------------------------------------- the run


def cmd_run(ws: Path, root: Path, manifest_path: Path, model: str, setting: str, cell: str = "", channel: str = "",
            retry: bool = False, limit: int = 0, workers: int = 4, batch: bool = False, phenomena: Path | None = None,
            wait: bool = True) -> dict:
    """One model over every unit of a setting (or of one cell of it) for the phenomena that passed the check of the list."""
    if model not in M.MODELS:
        raise SystemExit(f"unknown model {model}; one of {', '.join(M.MODELS)}")
    channel_used, _ = M.endpoint(model, channel)
    if batch and channel_used != "anthropic":
        raise SystemExit("batch is for the models on the Anthropic channel")
    cf = U.check_file(ws, root, manifest_path)
    if not cf.exists():
        raise SystemExit(f"the check of this list not found ({cf}); run check first")
    check = read_json(cf)
    if check["manifest"]["file_sha256"] != sha256_bytes(manifest_path.read_bytes()):
        raise SystemExit("the list changed since the check; run check again")
    pkgs = load_packages(ws, check)
    if phenomena:
        chosen = set(read_json(phenomena))
        pkgs = {phen: pkg for phen, pkg in pkgs.items() if phen in chosen}
    names = [cell] if cell else [c.name for c in C.cells_of(setting)]
    out = {"asked": 0, "failed": 0}
    for name in names:
        units = C.cell_units(ws, pkgs, setting, name)
        run = {"setting": setting, "cell": name, "model": model, "channel": channel_used, "manifest_sha256": check["manifest"]["file_sha256"]}
        todo = [u for u in units if needs_call(read_json_or_none(record_path(root, setting, model, name, u["unit_id"])), retry)]
        todo = todo[:limit] if limit else todo
        for image in {u["image"]["sha256"]: u["image"] for u in todo if u["image"]}.values():
            U.jpeg_copy(ws, image, root)                  # made once, before the calls run side by side
        max_output = M.MODELS[model]["cap"] * (2 if retry else 1)
        label = f"{setting}/{name}/{model}"
        print(f"{label}: {len(units)} units, {len(todo)} to ask", flush=True)
        if batch:
            recs = run_batches(ws, root, run, todo, {u["unit_id"]: u for u in units}, max_output, wait)
        else:
            with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
                recs = list(pool.map(lambda u: ask_unit(ws, root, run, u, max_output), todo))
        failed = sum(1 for r in recs if r.get("error") or truncated(r))
        print(f"{label}: asked {len(recs)}, {failed} failed or truncated", flush=True)
        out["asked"] += len(recs)
        out["failed"] += failed
    return out
