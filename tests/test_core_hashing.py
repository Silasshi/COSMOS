"""Hash discipline: hashes are computed over raw bytes, and text written
by the pipeline never gains carriage returns on Windows: either would
silently change every fingerprint.
"""

import hashlib

from cosmos.hashing import sha256_bytes, sha256_file
from cosmos.textio import read_text, write_text


def test_sha256_is_over_raw_bytes():
    assert sha256_bytes(b"a\nb") == hashlib.sha256(b"a\nb").hexdigest()


def test_written_text_keeps_lf_only(tmp_path):
    path = tmp_path / "sample.txt"
    write_text(path, "line one\nline two\n")
    raw = path.read_bytes()
    assert b"\r" not in raw
    assert read_text(path) == "line one\nline two\n"


def test_file_hash_matches_content_hash(tmp_path):
    path = tmp_path / "sample.txt"
    write_text(path, "content\n")
    assert sha256_file(path) == sha256_bytes("content\n".encode("utf-8"))
