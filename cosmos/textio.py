"""Byte-honest text IO.

All reads and writes go through bytes: Python's text mode translates
newlines on Windows, which silently changes every hash and every
byte-for-byte comparison. UTF-8 is the only encoding in this codebase;
text is read with LF line endings.
"""

from __future__ import annotations

from pathlib import Path


def read_text(path: Path) -> str:
    """The file's text with CRLF line endings read as LF, so that a checkout that translated them reads the same."""
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode("utf-8"))
