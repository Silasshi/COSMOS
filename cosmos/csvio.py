"""CSV / JSON persistence with the fixed per-layer layout.

Each filtering layer freezes into four kinds of file:
  admitted-all.csv          surviving rows
  discarded-<reason>.csv    one file per kill reason - the filename is the reason
  summary.json              counts, including zero-kill reasons, so the funnel
                            always balances exactly
  frozen.json               fingerprint downstream steps must check before reading

Writes are atomic (temp file + replace) and always LF/UTF-8: records are
compared by byte-level hashes, so newline translation would silently break
every fingerprint.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_csv(path: Path, columns: tuple[str, ...], rows: list[dict]) -> None:
    import io

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    atomic_write_text(path, buf.getvalue())


def read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_layer(
    layer_dir: Path,
    columns: tuple[str, ...],
    admitted: list[dict],
    discarded: dict[str, list[dict]],
    extra_summary: dict | None = None,
    discard_columns: tuple[str, ...] | None = None,
) -> None:
    """Write the four-file layout. `discarded` must list every kill reason in
    the closed set, including reasons that killed nothing. Discard files may
    carry their own columns (e.g. a `reason` column)."""
    write_csv(layer_dir / "admitted-all.csv", columns, admitted)
    for reason, rows in sorted(discarded.items()):
        write_csv(layer_dir / f"discarded-{reason}.csv", discard_columns or columns, rows)
    summary = {
        "input": len(admitted) + sum(len(r) for r in discarded.values()),
        "admitted": len(admitted),
        "discarded": {reason: len(rows) for reason, rows in sorted(discarded.items())},
    }
    if extra_summary:
        summary.update(extra_summary)
    atomic_write_text(layer_dir / "summary.json", json.dumps(summary, ensure_ascii=False, indent=1) + "\n")
    frozen = {
        "frozen_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "admitted_sha256": sha256_file(layer_dir / "admitted-all.csv"),
        "admitted_count": len(admitted),
    }
    atomic_write_text(layer_dir / "frozen.json", json.dumps(frozen, indent=1) + "\n")


def check_frozen(layer_dir: Path) -> None:
    """Downstream steps call this before reading a layer."""
    frozen = json.loads((layer_dir / "frozen.json").read_text(encoding="utf-8"))
    actual = sha256_file(layer_dir / "admitted-all.csv")
    if actual != frozen["admitted_sha256"]:
        raise RuntimeError(
            f"{layer_dir.name}: admitted-all.csv does not match its freeze fingerprint"
        )
