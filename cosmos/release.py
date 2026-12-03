"""The release lists and the phenomenon packages they name.

A release list (manifest) names, for each phenomenon, the hash of its package. A phenomenon
withdrawn after release is recorded in `withdrawn.json` and left out of the evaluation; the list
itself is never edited.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .hashing import sha256_bytes
from .io import kept, read_json
from .paths import F_PHENOMENON, Workspace

# The totals of the release.
TOTALS = {"phenomena": 639, "real_images": 639, "counterfactual_images": 1002, "images": 1641, "questions": 4923}


def check_totals(phenomena: int, real_images: int, counterfactual_images: int) -> None:
    """Stop when counts taken from the data are not the release's totals."""
    got = {"phenomena": phenomena, "real_images": real_images, "counterfactual_images": counterfactual_images,
           "images": real_images + counterfactual_images}
    bad = [f"{k}: {got[k]} != {TOTALS[k]}" for k in got if got[k] != TOTALS[k]]
    if bad:
        raise SystemExit("totals differ from the release: " + "; ".join(bad))


def rows_sha256(rows: list[dict]) -> str:
    """The manifest's hash over its rows, as the manifest writer computes it."""
    return sha256_bytes(json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def load_manifest(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"file": str(path), "file_sha256": sha256_bytes(path.read_bytes()), "batch": data.get("batch"),
            "generated": data.get("generated", ""), "sha256": data.get("sha256", ""), "rows": data["phenomena"],
            "rows_ok": data.get("sha256", "") == rows_sha256(data["phenomena"])}


def release_number(release: str) -> int:
    """The number of a version of the release lists: "v10" -> 10. Versions compare by number, so v10 is later than v9."""
    m = re.fullmatch(r"v(\d+)", release)
    if not m:
        raise SystemExit(f"{release!r} is not a version of the release lists (v1, v2, ...)")
    return int(m.group(1))


def withdrawn(ws: Path, release: str | None = None) -> set[tuple[str, str]]:
    """The phenomena withdrawn after they were released: (phen_id, package hash) from
    question-design/release/withdrawn.json, a list of rows or {"phenomena": [rows]}; none while it is absent.
    A phenomenon released again after a fix comes back with another hash, so only the hash withdrawn is left out.
    A row with "from_release" takes effect from that version of the lists on: given the version read (release,
    such as "v9"), a withdrawal from a later version is not counted, so an earlier version reads as it was released;
    without a version every withdrawal counts."""
    f = Workspace(ws).release_dir / "withdrawn.json"
    if not f.exists():
        return set()
    data = read_json(f)
    rows = data if isinstance(data, list) else data.get("phenomena") or data.get("withdrawn") or []
    n = None if release is None else release_number(release)
    return {(r["phen_id"], r["package_sha256"]) for r in rows
            if n is None or "from_release" not in r or release_number(r["from_release"]) <= n}


def package_file(ws: Path, phen_id: str) -> Path:
    return Workspace(ws).question_runs / phen_id / F_PHENOMENON


def package_of(ws: Path, phen_id: str, sha: str) -> Path | None:
    """The phenomenon's package of this hash: the one in place, or an earlier one kept under attempts/ (a
    released phenomenon whose questions were built again since); None when neither is."""
    return kept(Workspace(ws).question_runs / phen_id, F_PHENOMENON, sha)


def load_packages(ws: Path, check: dict, release: str | None = None) -> dict[str, dict]:
    """The passed phenomena's packages, each the one of the hash the check saw (in place, or kept under attempts/
    when the questions were built again since); a phenomenon withdrawn since is left out (by the version of the
    lists read, when it is given: see withdrawn)."""
    by_phen = {f["phen_id"]: f for f in check["phenomena"]}
    out, gone = {}, withdrawn(ws, release)
    for phen in check["passed"]:
        if (phen, by_phen[phen]["package_sha256"]) in gone:
            continue
        f = package_of(ws, phen, by_phen[phen]["package_sha256"])
        if f is None:
            raise SystemExit(f"{phen}: no package of the hash the check names, in place or under attempts/")
        out[phen] = json.loads(f.read_bytes().decode("utf-8"))
    return out


def real_candidate(pkg: dict) -> str:
    """The candidate id of the phenomenon's real image."""
    return next(c for c, g in pkg["gold"].items() if g.get("live") and g["anomaly"] == pkg["letters"]["anomaly"]["consistent"])
