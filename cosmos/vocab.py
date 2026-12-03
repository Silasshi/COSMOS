"""Word lists and frozen stems read from the prompt files, each from its single record point."""

from __future__ import annotations

from pathlib import Path

from . import mdblocks
from .paths import PROMPTS_ROOT

COMPARATIVE_TERMS_FILE = PROMPTS_ROOT / "construction" / "b_deduction" / "comparative-terms.md"
CHECK_VOCAB_FILE = PROMPTS_ROOT / "construction" / "d_questions" / "check-vocab.md"
EVALUATION_PROMPTS = PROMPTS_ROOT / "evaluation"


def vocab_list(path: Path, section: str) -> list[str]:
    _, sections = mdblocks.load_md(path)
    return list(mdblocks.vocab(sections, section, path))


def comparative_terms() -> list[str]:
    return vocab_list(COMPARATIVE_TERMS_FILE, "Terms")


def banned_context_words() -> list[str]:
    return (vocab_list(CHECK_VOCAB_FILE, "MARKER-WORDS") + vocab_list(CHECK_VOCAB_FILE, "F-SHAPE-WORDS")
            + vocab_list(CHECK_VOCAB_FILE, "CAMERA-WORDS"))


def marker_words() -> list[str]:
    return vocab_list(CHECK_VOCAB_FILE, "MARKER-WORDS")


def reading_banned_words() -> list[str]:
    return vocab_list(CHECK_VOCAB_FILE, "READING-LAW-PHRASES")


def stems() -> dict[str, str]:
    """The four frozen question stems (Anomaly, Law, and the two Form stems), read from their single record points."""
    out = {}
    for key, file, section in (
        ("stem_anomaly", "prompt06-anomaly.md", "STEM"),
        ("stem_law", "prompt07-law.md", "STEM"),
        ("stem_form_relation", "prompt08-form.md", "STEM relation-modification"),
        ("stem_form_variable", "prompt08-form.md", "STEM variable-modification"),
    ):
        path = EVALUATION_PROMPTS / file
        _, sections = mdblocks.load_md(path)
        out[key] = mdblocks.fenced(sections, section, path).strip()
    return out
