"""Cross-layer consistency checks.

A check never writes anything: it recomputes what a layer claims about
itself and reports what does not add up. The funnel must balance exactly -
admitted plus every kill class equals the input at every step, ids are
frozen at the collection snapshot and may only ever disappear, and every
shipped quote must still verify against the cached page text.
"""

from __future__ import annotations

from pathlib import Path

from cosmos import config, csvio
from cosmos.canonical import canonical
from cosmos.wiki import WikiClient

LAYERS = ("01-collecting", "02-domain-filtering", "03-law-pairing")


def _summary(ws: Path, layer: str) -> dict:
    import json

    return json.loads((config.layer_dir(ws, layer) / "summary.json").read_text(encoding="utf-8"))


def _admitted(ws: Path, layer: str) -> list[dict]:
    return csvio.read_csv(config.layer_dir(ws, layer) / "admitted-all.csv")


def check_funnel(ws: Path) -> str | None:
    prev_admitted = None
    for layer in LAYERS:
        s = _summary(ws, layer)
        total = s["admitted"] + sum(s["discarded"].values())
        if total != s["input"]:
            return f"{layer}: admitted + kills = {total} but input = {s['input']}"
        if prev_admitted is not None and s["input"] != prev_admitted:
            return f"{layer}: input = {s['input']} but upstream admitted = {prev_admitted}"
        prev_admitted = s["admitted"]
    return None


def check_id_lineage(ws: Path) -> str | None:
    ids_01 = [r["phen_id"] for r in _admitted(ws, "01-collecting")]
    if len(ids_01) != len(set(ids_01)):
        return "01-collecting: duplicate phen_id in admitted rows"
    allowed = set(ids_01)
    for layer in LAYERS[1:]:
        ids = {r["phen_id"] for r in _admitted(ws, layer)}
        if not ids <= allowed:
            return f"{layer}: {len(ids - allowed)} phen_id(s) not present upstream"
        allowed = ids
    pair_path = ws / "data-filtering" / "pair.csv"
    if pair_path.exists():
        pair_ids = {r["phen_id"] for r in csvio.read_csv(pair_path)}
        if not pair_ids <= allowed:
            return f"pair.csv: {len(pair_ids - allowed)} phen_id(s) not admitted by pairing"
    return None


def check_disciplines_closed(ws: Path) -> str | None:
    for name, rows in (
        ("02-domain-filtering", _admitted(ws, "02-domain-filtering")),
        ("pair.csv", csvio.read_csv(ws / "data-filtering" / "pair.csv")),
    ):
        bad = {r["discipline"] for r in rows} - set(config.DISCIPLINES)
        if bad:
            return f"{name}: illegal discipline label(s) {sorted(bad)}"
    return None


def check_quotes_verbatim(ws: Path, client: WikiClient) -> str | None:
    for row in csvio.read_csv(ws / "data-filtering" / "pair.csv"):
        page = canonical(client.full_extract(row["phenomenon"]))
        if row["variable_quote"] not in page:
            return f"{row['phen_id']}: variable_quote no longer verifies against the cached page"
        if row["variable"] not in row["variable_quote"]:
            return f"{row['phen_id']}: variable is not a substring of its variable_quote"
    return None


def run_all(ws: Path, client: WikiClient) -> list[tuple[str, str | None]]:
    results = [
        ("funnel", check_funnel(ws)),
        ("id-lineage", check_id_lineage(ws)),
        ("disciplines-closed", check_disciplines_closed(ws)),
        ("quotes-verbatim", check_quotes_verbatim(ws, client)),
    ]
    return results
