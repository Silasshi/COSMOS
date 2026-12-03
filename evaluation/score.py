"""Score the replies of one model on one setting.

No model is called. Each reply is read into one option letter or a failure (cosmos.scoring.outcome); the accuracy of a
question is counted on the real images, on the counterfactual images, and on the pairs (a pair is a phenomenon's real
image and one of its counterfactual images; it is right when both replies are); over the three questions a pair is
right when all six replies are. The chance lines come from the same scoring on uniformly random replies; the intervals
resample whole phenomena.

The replies are read from records, one JSON file per unit:

    <records>/<setting>/<model>/<cell>/<unit id>.json

holding at least `output_text` (the reply) and, when the call failed or was cut off at its cap, `error` or
`stop_reason`. The records a run writes (evaluation.run) are such records; so are the flattened records of the released
data. The phenomenon packages (letters and gold) are read from <packages>/<phen_id>/07-phenomenon.json.

A reply is one of: correct; wrong (a substantive option that is not the gold); abstain (the question's abstain option,
which is never the gold); refusal (refused by the API, or a reply with no answer tag that says it will not answer);
unparsed (no single letter of the question's options in the answer tag); failed (truncated, or the call failed outside
the model after every wait). Abstain, refusal and unparsed are scored as wrong and reported apart; a failed unit is not
scored and a cell with a unit on no record is incomplete.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from cosmos import scoring
from cosmos.io import read_json, write_json
from cosmos.paths import F_PHENOMENON
from cosmos.scoring import QUESTIONS

from .settings import cells as C

SIDES = ("real", "counterfactual", "paired")


def load_packages_dir(packages: Path) -> dict[str, dict]:
    """Every package under <packages>/<phen_id>/07-phenomenon.json, by phenomenon."""
    out = {f.parent.name: read_json(f) for f in sorted(Path(packages).glob(f"*/{F_PHENOMENON}"))}
    if not out:
        raise SystemExit(f"no package found under {packages}")
    return out


def read_cell(records: Path, setting: str, model: str, cell: str) -> dict[str, dict]:
    """The records of one cell of one model, by unit id."""
    d = Path(records) / setting / model / cell
    return {f.stem: read_json(f) for f in sorted(d.glob("*.json"))} if d.is_dir() else {}


def units_expected(pkg: dict, cell: C.Cell) -> list[tuple[str, str]]:
    """(candidate id, unit id) of each reply the cell gives for this phenomenon; a cell asked once per phenomenon has one
    reply (candidate ""), which is held against every image's own gold."""
    from . import units as U

    fid = pkg["phenomenon_name_id"]
    if cell.scope == "phenomenon":
        return [("", U.unit_id(pkg, "", "blind" if cell.question in QUESTIONS else ""))]
    real = U.real_candidate(pkg)
    return [(c, f"{fid}-{c}") for c, g in pkg["gold"].items() if g.get("live") and (cell.scope == "all" or c != real)]


def picks_of(pkgs: dict[str, dict], recs: dict[str, dict], cell: C.Cell) -> dict:
    """(phen_id, candidate, question) -> outcome of the reply, for every image of every phenomenon; a unit on no record is
    "missing"."""
    q = cell.question
    out = {}
    for phen, pkg in sorted(pkgs.items()):
        got = dict(units_expected(pkg, cell))
        for c, g in pkg["gold"].items():
            if g.get("live") and ("" in got or c in got):
                rec = recs.get(got[""] if "" in got else got[c])
                out[(phen, c, q)] = scoring.outcome(rec, pkg["letters"][q], g[q], q)
    return out


def score_cell(pkgs: dict[str, dict], recs: dict[str, dict], cell: C.Cell) -> dict:
    """The accuracy of one question cell: counts (k, n) on real images, on counterfactual images and on pairs, the
    failures by kind, and whether every unit has a record."""
    q = cell.question
    if q not in QUESTIONS:
        raise SystemExit(f"{cell.setting}/{cell.name} is a probe, not a question; it is read by evaluation.settings.probes")
    phenomena = scoring.phenomena_of(pkgs)
    picks = picks_of(pkgs, recs, cell)
    kinds = {k: v["kind"] for k, v in picks.items()}
    v = scoring.pair_values(phenomena, kinds)
    expected = {uid for pkg in pkgs.values() for _, uid in units_expected(pkg, cell)}
    out = {"cell": f"{cell.setting}/{cell.name}", "question": q, "units": len(expected), "missing": len(expected - set(recs)),
           "complete": expected <= set(recs) and not any(k in ("failed", "missing") for k in kinds.values())}
    for side in SIDES:
        out[side] = [int(sum(x for _, x in v[side][q])), len(v[side][q])]
    out["failures"] = dict(sorted(Counter(o["kind"] for o in picks.values() if o["kind"] in ("abstain", "refusal", "unparsed", "failed", "missing")).items()))
    return out


def score_setting(pkgs: dict[str, dict], records: Path, setting: str, model: str, chance_reps: int = 0) -> dict:
    """Every question cell of a setting for one model. For the setting the three questions of which are asked on every
    image (main, oracle, no-context, no-image), `all` counts the pairs on which all three are right on both images."""
    phenomena = scoring.phenomena_of(pkgs)
    report = {"setting": setting, "model": model, "phenomena": len(phenomena), "images": sum(1 + len(f["cfs"]) for f in phenomena),
              "pairs": sum(len(f["cfs"]) for f in phenomena), "cells": {}}
    picks_all, kinds_all = {}, {}
    for cell in C.cells_of(setting):
        if cell.question not in QUESTIONS:
            continue
        recs = read_cell(records, setting, model, cell.name)
        if not recs:
            continue
        report["cells"][cell.name] = score_cell(pkgs, recs, cell)
        picks_all[cell.name] = picks_of(pkgs, recs, cell)
    base = {c.name: c for c in C.cells_of(setting) if c.question in QUESTIONS}
    if all(n in picks_all for n in ("anomaly", "law", "form")) and all(base[n].question == q for n, q in zip(("anomaly", "law", "form"), QUESTIONS)):
        for n in ("anomaly", "law", "form"):
            kinds_all.update({k: v["kind"] for k, v in picks_all[n].items()})
        v = scoring.pair_values(phenomena, kinds_all)
        report["all"] = [int(sum(x for _, x in v["three"])), len(v["three"])]
        report["metrics"] = scoring.pair_metrics(phenomena, kinds_all)
        report["bootstrap"] = {q: scoring.boot_phenomena(v["paired"][q]) for q in QUESTIONS} | {"three": scoring.boot_phenomena(v["three"])}
        if chance_reps:
            report["chance"] = scoring.chance_simulated(phenomena, chance_reps)
        report["chance_closed_form"] = chance_pairs(pkgs)
    return report


def chance_pairs(pkgs: dict[str, dict]) -> dict:
    """The chance lines in closed form for these phenomena (cosmos.scoring.chance_closed_form)."""
    from . import units as U

    pairs = []
    for phen, pkg in sorted(pkgs.items()):
        real = U.real_candidate(pkg)
        for c, g in pkg["gold"].items():
            if g.get("live") and c != real:
                pairs.append({"phen_id": phen, "cf_candidate": c, "form_options": len(pkg["order"]["form"])})
    return scoring.chance_closed_form(pairs)


def cmd_score(packages: Path, records: Path, setting: str, model: str, out: Path | None = None, chance_reps: int = 0) -> dict:
    """Score a model on a setting from its records -> <out> when given; the report is also returned."""
    report = score_setting(load_packages_dir(packages), records, setting, model, chance_reps)
    if out:
        write_json(out, report)
    for name, c in report["cells"].items():
        print(f"{setting}/{name}: real {c['real'][0]}/{c['real'][1]}, counterfactual {c['counterfactual'][0]}/{c['counterfactual'][1]}, "
              f"both {c['paired'][0]}/{c['paired'][1]}" + ("" if c["complete"] else f"; incomplete ({c['missing']} units on no record)"), flush=True)
    return report
