"""Parser for the frozen-string markdown files under prompts/.

File shape: optional YAML frontmatter between `---` lines, then `##`
sections. The first fenced code block inside a section is that section's
machine-readable payload (a frozen string, or a vocabulary list). Prose
outside fenced blocks is for human readers and is never delivered.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from .textio import read_text

SLOT_RE = re.compile(r"\[[A-Z][A-Z_]*\]")


class PromptFormatError(Exception):
    pass


def load_md(path: Path) -> tuple[dict, dict[str, str]]:
    """Return (frontmatter, {section heading: section body})."""
    return parse_md(read_text(path))


def parse_md(text: str) -> tuple[dict, dict[str, str]]:
    """load_md on a file's text."""
    meta: dict = {}
    if text.startswith("---\n"):
        end = text.index("\n---\n", 4)
        meta = yaml.safe_load(text[4:end]) or {}
        text = text[end + 5 :]
    sections: dict[str, str] = {}
    current = None
    lines: list[str] = []
    for line in text.split("\n"):
        if line.startswith("## "):
            if current is not None:
                sections[current] = "\n".join(lines)
            current = line[3:].strip()
            lines = []
        elif current is not None:
            lines.append(line)
    if current is not None:
        sections[current] = "\n".join(lines)
    return meta, sections


def fenced(sections: dict[str, str], name: str, path: Path) -> str:
    """The first fenced code block of a section, without the fences."""
    if name not in sections:
        raise PromptFormatError(f"{path}: missing section '{name}'")
    body = sections[name]
    match = re.search(r"^```[^\n]*\n(.*?)\n```", body, re.DOTALL | re.MULTILINE)
    if match is None:
        raise PromptFormatError(f"{path}: section '{name}' has no fenced block")
    return match.group(1)


def vocab(sections: dict[str, str], name: str, path: Path) -> tuple[str, ...]:
    """A fenced block read as a list: one non-empty entry per line."""
    block = fenced(sections, name, path)
    entries = tuple(line.strip() for line in block.split("\n") if line.strip())
    if not entries:
        raise PromptFormatError(f"{path}: vocabulary '{name}' is empty")
    return entries


def fill(template: str, mapping: dict[str, str], where: str) -> str:
    """Substitute [SLOT] tokens. An unresolved slot is a hard failure:
    a silently empty slot would change what the model sees."""
    out = template
    for key, value in mapping.items():
        out = out.replace(f"[{key}]", value)
    leftover = SLOT_RE.search(out)
    if leftover:
        raise PromptFormatError(f"{where}: unresolved slot {leftover.group(0)}")
    return out
