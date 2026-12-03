"""Step: phenomenon collecting by model enumeration.

The model proposes candidate phenomena cell by cell over a fixed grid
(discipline areas and everyday settings, frozen in the prompt file) and
names the English Wikipedia article for each. Nothing the model says decides
admission: every title is resolved against Wikipedia, and only a real,
non-disambiguation article enters the pool. This step only ever adds
candidates; it never judges them - judgement belongs to the two steps after
it.

Two phases, like the judged steps:
  run       one call per (cell, round), resumable through an append-only
            ledger. Each round injects the cell's earlier proposals as a
            do-not-repeat list; a cell closes when a round adds fewer than
            STOP_NEW newly resolved titles or MAX_ROUNDS is reached.
  finalize  dedupe by resolved title and QID, freeze ids, write the layer
            (admitted pool plus the two mechanical kill classes).
"""

from __future__ import annotations

import collections
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cosmos import config, csvio, mdblocks
from cosmos.prompts import load_prompt
from cosmos.wiki import WikiClient

from .common import MechanicalFailure, append_ledger, guard_prompt_version, judged_call

STEP = "data-filtering.enumeration"
PROMPT_FILE = "01-enumeration.md"

ROUND_SIZE = 50  # entries requested per call
STOP_NEW = 5  # a round adding fewer newly resolved titles closes the cell
MAX_ROUNDS = 6

KILL_CLASSES = ("missing-page", "disambiguation")
COLUMNS = ("phen_id", "title", "qid", "url", "domain_hint", "cells", "proposed_names")

SCHEMA = {
    "type": "object",
    "properties": {
        "phenomena": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "wikipedia_title": {"type": "string"},
                    "discipline": {"enum": list(config.DISCIPLINES)},
                },
                "required": ["name", "wikipedia_title", "discipline"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["phenomena"],
    "additionalProperties": False,
}

_LOCK = threading.Lock()


def validate_payload(payload: dict) -> None:
    entries = payload.get("phenomena")
    if not isinstance(entries, list):
        raise MechanicalFailure("phenomena is not a list")
    for entry in entries:
        if not isinstance(entry, dict) or not str(entry.get("wikipedia_title", "")).strip():
            raise MechanicalFailure(f"entry without a wikipedia_title: {entry!r}")
        if entry.get("discipline") not in config.DISCIPLINES:
            raise MechanicalFailure(f"illegal discipline: {entry!r}")


def load_cells(prompts_dir: Path) -> list[tuple[str, str]]:
    """The frozen grid: (cell id, text delivered in the Cell slot)."""
    path = prompts_dir / PROMPT_FILE
    _meta, sections = mdblocks.load_md(path)
    cells: list[tuple[str, str]] = []
    for line in mdblocks.vocab(sections, "Cells", path):
        cell_id, _, text = line.partition("|")
        cell_id, text = cell_id.strip(), text.strip()
        if not cell_id or not text:
            raise mdblocks.PromptFormatError(f"{path}: malformed cell line {line!r}")
        cells.append((cell_id, text))
    ids = [c for c, _ in cells]
    if len(ids) != len(set(ids)):
        raise mdblocks.PromptFormatError(f"{path}: duplicate cell id")
    return cells


def clean_title(raw: str) -> str:
    """Normalise a proposed title the way a reader would type it into
    Wikipedia: whitespace folded, underscores as spaces, no section
    fragment. Anything the API cannot take (a pipe, an empty string) becomes
    the empty string and dies as missing-page."""
    text = str(raw).replace("_", " ").split("#", 1)[0]
    text = re.sub(r"\s+", " ", text).strip()
    if not text or "|" in text or len(text) > 255:
        return ""
    return text


def page_url(title: str) -> str:
    return "https://en.wikipedia.org/wiki/" + title.replace(" ", "_")


def resolve(client: WikiClient, titles: list[str]) -> dict[str, dict]:
    """Resolve proposed titles; each maps to {status, title, qid} where
    status is 'ok' or one of KILL_CLASSES and title is the canonical title."""
    wanted = sorted({t for t in titles if t})
    meta, redirects = client.page_meta(wanted) if wanted else ({}, {})
    out: dict[str, dict] = {}
    for proposed in titles:
        if not proposed:
            out[proposed] = {"status": "missing-page", "title": proposed, "qid": ""}
            continue
        canon = redirects.get(proposed, proposed)
        m = meta.get(canon)
        if m is None or m.get("missing"):
            out[proposed] = {"status": "missing-page", "title": proposed, "qid": ""}
        elif m.get("disambiguation"):
            out[proposed] = {"status": "disambiguation", "title": canon, "qid": m.get("qid", "")}
        else:
            out[proposed] = {"status": "ok", "title": canon, "qid": m.get("qid", "")}
    return out


def ledger_path(ws: Path) -> Path:
    return config.layer_dir(ws, "01-collecting") / "enumeration.jsonl"


def read_rounds(ws: Path) -> dict[str, list[dict]]:
    rounds: dict[str, list[dict]] = collections.defaultdict(list)
    path = ledger_path(ws)
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    entry = json.loads(line)
                    rounds[entry["cell"]].append(entry)
    for entries in rounds.values():
        entries.sort(key=lambda e: e["round"])
    return rounds


def cell_closed(entries: list[dict]) -> bool:
    return bool(entries) and (entries[-1]["closed"] or len(entries) >= MAX_ROUNDS)


def _listed_block(entries: list[dict]) -> str:
    seen: set[str] = set()
    for e in entries:
        for proposed, res in e["resolution"].items():
            seen.add(proposed)
            if res["status"] == "ok":
                seen.add(res["title"])
    return "\n".join(f"- {t}" for t in sorted(seen)) if seen else "(none yet)"


def _run_cell(ws: Path, client: WikiClient, prompt, cell_id: str, text: str, entries: list[dict]) -> int:
    calls = 0
    while not cell_closed(entries):
        round_no = len(entries) + 1
        user = prompt.fill(cell=text, count=str(ROUND_SIZE), already_listed=_listed_block(entries))
        payload, meta = judged_call(
            config.calls_dir(ws), STEP, prompt, config.ENUM_MODEL, user, SCHEMA,
            validate_payload, f"{cell_id}#{round_no}",
        )
        calls += 1
        proposed = [
            {
                "name": str(p["name"]).strip(),
                "wikipedia_title": clean_title(p["wikipedia_title"]),
                "discipline": p["discipline"],
            }
            for p in payload["phenomena"]
        ]
        with _LOCK:  # one Wikipedia client, one throttle
            resolution = resolve(client, [p["wikipedia_title"] for p in proposed])
        known = {r["title"] for e in entries for r in e["resolution"].values() if r["status"] == "ok"}
        new_titles = {r["title"] for r in resolution.values() if r["status"] == "ok"} - known
        entry = {
            "cell": cell_id,
            "round": round_no,
            "proposed": proposed,
            "resolution": resolution,
            "new_resolved": len(new_titles),
            "closed": len(new_titles) < STOP_NEW,
            "prompt_version": prompt.version,
            "response_id": meta["response_id"],
            "call_round": meta["round"],  # mechanical re-asks, not the enumeration round
        }
        with _LOCK:
            append_ledger(ledger_path(ws), entry)
        entries.append(entry)
    return calls


def run(
    ws: Path,
    client: WikiClient,
    prompts_dir: Path,
    cells: set[str] | None = None,
    workers: int = 4,
) -> dict:
    prompt = load_prompt(prompts_dir / PROMPT_FILE)
    grid = load_cells(prompts_dir)
    if cells is not None:
        unknown = cells - {c for c, _ in grid}
        if unknown:
            raise SystemExit(f"unknown cell id(s): {sorted(unknown)}")
        grid = [(c, t) for c, t in grid if c in cells]
    rounds = read_rounds(ws)
    guard_prompt_version(
        {f"{e['cell']}#{e['round']}": e for es in rounds.values() for e in es}, prompt.version
    )
    pending = [(c, t) for c, t in grid if not cell_closed(rounds[c])]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(_run_cell, ws, client, prompt, c, t, rounds[c]) for c, t in pending]
        calls = sum(f.result() for f in futures)
    return {
        "cells_run": len(pending),
        "calls": calls,
        "cells_closed": sum(cell_closed(rounds[c]) for c, _ in grid),
        "cells_total": len(grid),
    }


def _hint(disciplines: list[str]) -> str:
    counts = collections.Counter(disciplines)
    best = max(counts.values(), default=0)
    for d in config.DISCIPLINES:  # ties resolve in the closed set's order
        if counts.get(d) == best:
            return d
    return ""


def finalize(ws: Path, prompts_dir: Path) -> dict:
    """Merge every round into the frozen pool. Refuses while any cell is
    still open: a half-enumerated grid is not a snapshot."""
    grid = load_cells(prompts_dir)
    rounds = read_rounds(ws)
    open_cells = [c for c, _ in grid if not cell_closed(rounds[c])]
    if open_cells:
        raise RuntimeError(f"{len(open_cells)} cell(s) not closed yet: {open_cells[:5]}...")

    # key -> merged row; a resolved page merges on QID (or canonical title
    # when the page has no Wikidata item); a kill merges on its title.
    pool: dict[str, dict] = {}
    kills: dict[str, dict[str, dict]] = {k: {} for k in KILL_CLASSES}
    for cell_id, _ in grid:
        for entry in rounds[cell_id]:
            for p in entry["proposed"]:
                res = entry["resolution"][p["wikipedia_title"]]
                if res["status"] == "ok":
                    target, key = pool, res["qid"] or f"title:{res['title']}"
                else:
                    target, key = kills[res["status"]], res["title"]
                row = target.setdefault(
                    key,
                    {"title": res["title"], "qid": res["qid"], "cells": set(),
                     "names": [], "disciplines": []},
                )
                if res["status"] == "ok" and res["title"] < row["title"]:
                    row["title"] = res["title"]  # same item, two titles: keep the first
                row["cells"].add(cell_id)
                if p["name"] and p["name"] not in row["names"]:
                    row["names"].append(p["name"])
                row["disciplines"].append(p["discipline"])

    def render(row: dict, phen_id: str = "") -> dict:
        return {
            "phen_id": phen_id,
            "title": row["title"],
            "qid": row["qid"],
            "url": page_url(row["title"]),
            "domain_hint": _hint(row["disciplines"]),
            "cells": ";".join(sorted(row["cells"])),
            "proposed_names": ";".join(row["names"]),
        }

    admitted = [render(r) for r in sorted(pool.values(), key=lambda r: r["title"])]
    for i, row in enumerate(admitted, start=1):
        row["phen_id"] = f"phen-{i:05d}"  # ids freeze here, in title order
    discarded = {
        k: [render(r) for r in sorted(v.values(), key=lambda r: r["title"])] for k, v in kills.items()
    }
    summary = {
        "model": config.ENUM_MODEL,
        "prompt_version": rounds[grid[0][0]][0]["prompt_version"],
        "round_size": ROUND_SIZE,
        "stop_new": STOP_NEW,
        "max_rounds": MAX_ROUNDS,
        "cells": {
            c: {
                "rounds": len(rounds[c]),
                "proposed": sum(len(e["proposed"]) for e in rounds[c]),
                "new_resolved_per_round": [e["new_resolved"] for e in rounds[c]],
            }
            for c, _ in grid
        },
    }
    csvio.freeze_layer(config.layer_dir(ws, "01-collecting"), COLUMNS, admitted, discarded, summary)
    return {"admitted": len(admitted), "discarded": {k: len(v) for k, v in discarded.items()}}
