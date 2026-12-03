"""Step: domain filtering.

One page, one call, one verdict: the model reads the full page text and
answers three questions in order - is the subject a phenomenon of the
external natural world, can that phenomenon itself be captured in a real
original image with any imaging instrument, and which of the five disciplines
studies it. Machine checks, not the model, decide admission:
  - an admitted row must carry exactly one of the five disciplines
    ("other" is not a legal label anywhere in this layer);
  - a discarded row must carry one of the five kill categories and a
    non-empty one-sentence reason - a missing category or an empty reason
    is a mechanical failure and the row is re-asked, not killed;
  - at finalize, verdicts and input rows must align 1:1; any mismatch voids
    the layer instead of shipping a silently shifted mapping.
The kill categories are a closed set so the funnel is reported and
spot-checked per category (one discard file each). The model sees the page
text alone: the discipline hint recorded at collection time is not passed
in, so the label is an independent second reading and the hint/label
agreement rate is a free consistency figure for calibration.
"""

from __future__ import annotations

from pathlib import Path

from cosmos import config, csvio
from cosmos.canonical import canonical
from cosmos.prompts import load_prompt
from cosmos.wiki import WikiClient

from . import collecting
from .common import MechanicalFailure, append_ledger, guard_prompt_version, judged_call, read_ledger

STEP = "data-filtering.domain-filtering"
PROMPT_FILE = "02-observable.md"

KILL_CLASSES = (
    "not-a-phenomenon",
    "medical-condition",
    "human-process",
    "not-observable",
    "off-discipline",
)

SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"enum": ["admit", "off-domain"]},
        "discipline": {"enum": list(config.DISCIPLINES)},
        "category": {"enum": list(KILL_CLASSES)},
        "reason": {"type": "string"},
    },
    "required": ["verdict"],
    "additionalProperties": False,
}

ADMIT_COLUMNS = collecting.COLUMNS + ("discipline",)
DISCARD_COLUMNS = collecting.COLUMNS + ("category", "reason")


def validate_payload(payload: dict) -> None:
    verdict = payload.get("verdict")
    # The verdict's own fields are enforced. A stray other-verdict field is
    # tolerated (the API's schema enforcement cannot express conditional
    # shapes, and models systematically attach e.g. a discipline to a
    # borderline off-domain kill); stray_field() records it in the ledger.
    if verdict == "admit":
        if payload.get("discipline") not in config.DISCIPLINES:
            raise MechanicalFailure(f"admit without a legal discipline: {payload}")
    elif verdict == "off-domain":
        if payload.get("category") not in KILL_CLASSES:
            raise MechanicalFailure(f"off-domain without a legal category: {payload}")
        if not str(payload.get("reason", "")).strip():
            raise MechanicalFailure("off-domain with an empty reason")
    else:
        raise MechanicalFailure(f"unknown verdict: {verdict!r}")


def stray_field(payload: dict) -> bool:
    verdict = payload.get("verdict")
    if verdict == "admit":
        return "reason" in payload or "category" in payload
    return "discipline" in payload


def _ledger_path(ws: Path) -> Path:
    return config.layer_dir(ws, "02-domain-filtering") / "ledger.jsonl"


def provisional_admitted(ws: Path) -> list[dict]:
    """Admitted rows joined from the (possibly incomplete) verdict ledger,
    for running the next step before this layer freezes. Every downstream
    check still runs in full at finalize time; this only lets already-judged
    admits move on while the rest of the layer is paused."""
    source = config.layer_dir(ws, "01-collecting")
    csvio.check_frozen(source)
    rows = csvio.read_csv(source / "admitted-all.csv")
    ledger = read_ledger(_ledger_path(ws))
    versions = {e["prompt_version"] for e in ledger.values()}
    if len(versions) > 1:
        raise RuntimeError(f"domain-filtering ledger mixes prompt versions {sorted(versions)}")
    return [
        {**row, "discipline": ledger[row["phen_id"]]["discipline"]}
        for row in rows
        if ledger.get(row["phen_id"], {}).get("verdict") == "admit"
    ]


def run(
    ws: Path,
    client: WikiClient,
    prompts_dir: Path,
    limit: int | None = None,
    ids: set[str] | None = None,
) -> dict:
    source = config.layer_dir(ws, "01-collecting")
    csvio.check_frozen(source)
    rows = csvio.read_csv(source / "admitted-all.csv")
    prompt = load_prompt(prompts_dir / PROMPT_FILE)
    ledger = read_ledger(_ledger_path(ws))
    guard_prompt_version(ledger, prompt.version)

    pending = [r for r in rows if r["phen_id"] not in ledger]
    if ids is not None:
        pending = [r for r in pending if r["phen_id"] in ids]
    if limit is not None:
        pending = pending[:limit]
    done = 0
    for row in pending:
        page = canonical(client.full_extract(row["title"]))
        user = prompt.fill(title=row["title"], url=row["url"], page_text=page)
        payload, meta = judged_call(
            config.calls_dir(ws), STEP, prompt, config.FILTER_MODEL, user, SCHEMA,
            validate_payload, row["phen_id"],
        )
        admitted = payload["verdict"] == "admit"
        append_ledger(
            _ledger_path(ws),
            {
                "phen_id": row["phen_id"],
                "verdict": payload["verdict"],
                "discipline": payload.get("discipline", "") if admitted else "",
                "category": "" if admitted else payload.get("category", ""),
                "reason": "" if admitted else payload.get("reason", ""),
                "stray_field": stray_field(payload),
                "prompt_version": prompt.version,
                **meta,
            },
        )
        done += 1
    return {"judged": done, "remaining": len(rows) - len(ledger) - done}


def finalize(ws: Path) -> dict:
    source = config.layer_dir(ws, "01-collecting")
    csvio.check_frozen(source)
    rows = csvio.read_csv(source / "admitted-all.csv")
    ledger = read_ledger(_ledger_path(ws))

    input_ids = {r["phen_id"] for r in rows}
    judged_ids = set(ledger)
    if input_ids != judged_ids:
        missing, extra = input_ids - judged_ids, judged_ids - input_ids
        raise RuntimeError(
            f"verdicts do not align 1:1 with input rows "
            f"(missing {len(missing)}, extraneous {len(extra)}); layer voided"
        )

    admitted, discarded = [], {name: [] for name in KILL_CLASSES}
    for row in rows:
        entry = ledger[row["phen_id"]]
        if entry["verdict"] == "admit":
            admitted.append({**row, "discipline": entry["discipline"]})
        else:
            category = entry["category"]
            if category not in KILL_CLASSES:
                raise RuntimeError(f"{row['phen_id']}: ledger carries illegal category {category!r}")
            discarded[category].append({**row, "category": category, "reason": entry["reason"]})
    layer = config.layer_dir(ws, "02-domain-filtering")
    csvio.freeze_layer(
        layer, ADMIT_COLUMNS, admitted, discarded, discard_columns=DISCARD_COLUMNS
    )
    return {
        "input": len(rows),
        "admitted": len(admitted),
        "discarded": {k: len(v) for k, v in discarded.items()},
    }
