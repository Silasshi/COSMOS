"""Canonical plaintext.

The quote check requires verbatim quotes to be exact substrings of the page
text. "Page text" everywhere in this pipeline means the canonical form
defined here, and the model is always shown the canonical form itself, so
the check and the model read the same bytes. The canonicalisation is exactly:
Unicode NFC, then every whitespace run collapsed to a single ASCII space,
then outer whitespace stripped. Nothing else is altered.
"""

from __future__ import annotations

import re
import unicodedata

_WS_RUN = re.compile(r"\s+")


def canonical(text: str) -> str:
    return _WS_RUN.sub(" ", unicodedata.normalize("NFC", text)).strip()
