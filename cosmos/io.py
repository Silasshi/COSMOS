"""JSON and file helpers shared by every step: whole-file writes, attempt folders, hashes."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

from .hashing import sha256_bytes, sha256_file  # noqa: F401  (re-exported)


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_whole(path: Path, text: str) -> None:
    """Write the file whole or not at all (a temporary file moved into place): a step killed while
    it writes leaves the earlier file, or none, never half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:                     # Windows: a reader has the file open for a moment
            if attempt == 4:
                raise
            time.sleep(0.5)


def write_json(path: Path, payload) -> None:
    write_whole(path, json.dumps(payload, ensure_ascii=False, indent=1))


def read_json_or_none(path: Path):
    """A JSON file, or None when it is missing or unreadable (half written by a step that was killed)."""
    try:
        return read_json(path)
    except (OSError, ValueError):
        return None


def need(path: Path, what: str) -> dict:
    if not path.exists():
        sys.exit(f"{what} not found ({path}); run the earlier step first")
    return read_json(path)


def next_attempt(d: Path) -> Path:
    """d/attempts/<n>/ for the next free n (created)."""
    n = 1
    while (d / "attempts" / str(n)).exists():
        n += 1
    out = d / "attempts" / str(n)
    out.mkdir(parents=True)
    return out


def retire(d: Path, *names: str, into: Path | None = None) -> Path | None:
    """Move the earlier results named (files or folders directly in d) into d/attempts/<n>/ (or
    `into`) before a step writes new ones: nothing is overwritten. Returns where they went, or None
    when there was nothing to move."""
    present = [n for n in names if (d / n).exists()]
    if not present:
        return None
    into = into or next_attempt(d)
    for n in present:
        shutil.move(str(d / n), str(into / n))
    return into


def set_aside(d: Path, names: list[str]) -> None:
    """Like retire, but a name may be a path below d (02-editing/c1): kept at the same path."""
    present = [n for n in names if (d / n).exists()]
    if not present:
        return
    dest = next_attempt(d)
    for name in present:
        (dest / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(d / name), str(dest / name))


def kept(d: Path, name: str, sha: str) -> Path | None:
    """The file of this hash: d/name, or the earlier one a step done again moved to d/attempts/<n>/name; None
    when neither is it."""
    for f in [d / name] + sorted(d.glob(f"attempts/*/{name}")):
        if f.is_file() and sha256_file(f) == sha:
            return f
    return None


def stamp() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
