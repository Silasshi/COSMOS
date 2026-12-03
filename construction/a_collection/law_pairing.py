"""Step: phenomenon-law pairing.

The model reads the full page, names the phenomenon's defining feature from
the page's opening definition, and returns the governing variable: the
variable the page itself says the defining feature depends on, with the
sentence that says so. Two machine checks make fabrication die mechanically:
  - the quoted sentence must be an exact substring of the canonical page
    text the model was shown;
  - the variable must be a substring of the quote.
A check failure gets exactly one retry carrying the specific check errors; a
row that fails again is recorded under the distinct kill class
`check-failed` (a copying failure), never merged with
`no-governing-variable` (the page really has no qualifying sentence).

One phenomenon, one row: the model judges the principal governing variable
of the defining feature, and the other candidates it saw go to the ledger
only, where the spot-check can audit the choice. The governed quantity, the
response and the law's standard name (when one exists) are completed by the
text-based derivation step; no law page is required.
"""

from __future__ import annotations

from pathlib import Path

from cosmos import config, csvio
from cosmos.canonical import canonical
from cosmos.prompts import load_prompt
from cosmos.wiki import WikiClient

from . import domain_filtering
from .common import MechanicalFailure, append_ledger, guard_prompt_version, judged_call, read_ledger

STEP = "data-filtering.law-pairing"
PROMPT_FILE = "03-attributable.md"

SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"enum": ["paired", "no-governing-variable"]},
        "defining_feature": {"type": "string"},
        "variable": {"type": "string"},
        "variable_quote": {"type": "string"},
        "justification": {"type": "string"},
        "other_candidates": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict"],
    "additionalProperties": False,
}

PAIR_FIELDS = ("defining_feature", "variable", "variable_quote", "justification")
KILL_CLASSES = ("no-governing-variable", "check-failed")
ADMIT_COLUMNS = domain_filtering.ADMIT_COLUMNS + ("variable",)
DISCARD_COLUMNS = domain_filtering.ADMIT_COLUMNS + ("reason",)


def validate_payload(payload: dict) -> None:
    verdict = payload.get("verdict")
    if verdict == "paired":
        for key in PAIR_FIELDS:
            if not str(payload.get(key, "")).strip():
                raise MechanicalFailure(f"paired with empty field {key!r}")
        candidates = payload.get("other_candidates", [])
        if not isinstance(candidates, list) or not all(isinstance(c, str) for c in candidates):
            raise MechanicalFailure("other_candidates must be a list of strings")
    elif verdict == "no-governing-variable":
        # A stray defining_feature or justification on a no-variable verdict is
        # tolerated (models attach the feature they identified in step 1); a
        # variable or quote is a pair without a paired verdict and is re-asked.
        if any(str(payload.get(key, "")).strip() for key in ("variable", "variable_quote")):
            raise MechanicalFailure("verdict 'no-governing-variable' must not carry a pair")
    else:
        raise MechanicalFailure(f"unknown verdict: {verdict!r}")


def check_pair(payload: dict, page_text: str) -> tuple[dict | None, list[str]]:
    """Returns (checked pair, check failure descriptions). The pair is None when
    any check fails."""
    quote = canonical(payload["variable_quote"])
    variable = canonical(payload["variable"])
    problems = []
    if quote not in page_text:
        problems.append("variable_quote is not an exact substring of the page text")
    if variable not in quote:
        problems.append("variable is not a substring of variable_quote")
    if problems:
        return None, problems
    return (
        {
            "defining_feature": str(payload["defining_feature"]).strip(),
            "variable": variable,
            "variable_quote": quote,
            "justification": str(payload["justification"]).strip(),
            "other_candidates": [
                c.strip() for c in payload.get("other_candidates", []) if str(c).strip()
            ],
        },
        [],
    )


def _ledger_path(ws: Path) -> Path:
    return config.layer_dir(ws, "03-law-pairing") / "ledger.jsonl"


def run(
    ws: Path,
    client: WikiClient,
    prompts_dir: Path,
    limit: int | None = None,
    ids: set[str] | None = None,
    provisional: bool = False,
) -> dict:
    if provisional:
        # Pair already-judged admits while the filtering layer is paused;
        # finalize still requires the frozen layer and re-runs every check.
        rows = domain_filtering.provisional_admitted(ws)
    else:
        source = config.layer_dir(ws, "02-domain-filtering")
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

        def ask(feedback: str) -> dict:
            user = prompt.fill(
                title=row["title"],
                url=row["url"],
                discipline=row["discipline"],
                page_text=page,
                gate_feedback=feedback,
            )
            payload, meta = judged_call(
                config.calls_dir(ws), STEP, prompt, config.PAIR_MODEL, user, SCHEMA,
                validate_payload, row["phen_id"],
            )
            return {**payload, "_meta": meta}

        payload = ask("")
        rounds = 1
        pair, failures = None, []
        if payload["verdict"] == "paired":
            pair, failures = check_pair(payload, page)
            if failures:
                feedback = (
                    "Your previous answer failed these machine checks; fix them or, if the "
                    "page truly has no qualifying sentence, answer no-governing-variable:\n- "
                    + "\n- ".join(failures)
                )
                payload = ask(feedback)
                rounds = 2
                if payload["verdict"] == "paired":
                    pair, failures = check_pair(payload, page)
                else:
                    pair, failures = None, []

        if payload["verdict"] == "no-governing-variable":
            verdict = "no-governing-variable"
        elif pair is not None:
            verdict = "paired"
        else:
            verdict = "check-failed"
        append_ledger(
            _ledger_path(ws),
            {
                "phen_id": row["phen_id"],
                "verdict": verdict,
                **(pair or {key: "" for key in PAIR_FIELDS} | {"other_candidates": []}),
                "check_failures": failures,
                "rounds": rounds,
                "prompt_version": prompt.version,
                **payload["_meta"],
            },
        )
        done += 1
    return {"judged": done, "remaining": len(rows) - len(ledger) - done}


def finalize(ws: Path) -> dict:
    source = config.layer_dir(ws, "02-domain-filtering")
    csvio.check_frozen(source)
    rows = csvio.read_csv(source / "admitted-all.csv")
    ledger = read_ledger(_ledger_path(ws))

    input_ids = {r["phen_id"] for r in rows}
    if input_ids != set(ledger):
        missing, extra = input_ids - set(ledger), set(ledger) - input_ids
        raise RuntimeError(
            f"verdicts do not align 1:1 with input rows "
            f"(missing {len(missing)}, extraneous {len(extra)}); layer voided"
        )

    admitted, discarded = [], {name: [] for name in KILL_CLASSES}
    pair_rows: list[dict] = []
    for row in rows:
        entry = ledger[row["phen_id"]]
        if entry["verdict"] == "paired":
            admitted.append({**row, "variable": entry["variable"]})
            pair_rows.append(
                {
                    "phen_id": row["phen_id"],
                    "phenomenon": row["title"],
                    "discipline": row["discipline"],
                    "defining_feature": entry["defining_feature"],
                    "variable": entry["variable"],
                    "variable_quote": entry["variable_quote"],
                    "source_url": row["url"],
                }
            )
        elif entry["verdict"] == "no-governing-variable":
            discarded["no-governing-variable"].append(
                {**row, "reason": "no sentence states what the defining feature depends on"}
            )
        else:
            discarded["check-failed"].append(
                {**row, "reason": " | ".join(entry.get("check_failures", []))[:500]}
            )

    layer = config.layer_dir(ws, "03-law-pairing")
    csvio.freeze_layer(layer, ADMIT_COLUMNS, admitted, discarded, discard_columns=DISCARD_COLUMNS)
    csvio.write_csv(ws / "data-filtering" / "pair.csv", config.PAIR_CSV_COLUMNS, pair_rows)
    return {
        "input": len(rows),
        "admitted": len(admitted),
        "pair_rows": len(pair_rows),
        "discarded": {k: len(v) for k, v in discarded.items()},
    }
