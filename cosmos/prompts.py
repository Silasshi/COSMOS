"""Loader for frozen model-facing prompt files.

A prompt file is markdown with a `Version:` line and two mandatory sections,
`## System` and `## User Template`, each containing exactly one fenced code
block whose content is the frozen string. The user template carries
`{{slot}}` placeholders; filling must consume every placeholder and every
provided slot - a silently missing or extra slot would change what the
model sees without anything noticing. Slot values are data: they are never
rescanned for placeholders.

"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from .textio import read_text

_VERSION = re.compile(r"^Version:\s*(\S.*)$", re.MULTILINE)
_SLOT = re.compile(r"\{\{([a-z_]+)\}\}")

class PromptError(ValueError):
    pass


@dataclass(frozen=True)
class Prompt:
    path: Path
    version: str
    system: str
    user_template: str

    def fill(self, **slots: str) -> str:
        wanted = set(_SLOT.findall(self.user_template))
        given = set(slots)
        if wanted != given:
            raise PromptError(
                f"{self.path.name}: template slots {sorted(wanted)} != provided {sorted(given)}"
            )
        # Single-pass substitution: slot values are data and are never
        # rescanned, so braces inside a value (e.g. page text) stay intact.
        return _SLOT.sub(lambda m: slots[m.group(1)], self.user_template)

    def sha256(self) -> str:
        blob = (self.version + "\x00" + self.system + "\x00" + self.user_template).encode("utf-8")
        return hashlib.sha256(blob).hexdigest()


def _section_block(text: str, heading: str, path: Path) -> str:
    pattern = re.compile(
        rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL
    )
    match = pattern.search(text)
    if not match:
        raise PromptError(f"{path.name}: missing section '## {heading}'")
    blocks = re.findall(r"^```[a-z]*\n(.*?)\n```", match.group(1), re.MULTILINE | re.DOTALL)
    if len(blocks) != 1:
        raise PromptError(
            f"{path.name}: section '## {heading}' must contain exactly one fenced block"
        )
    return blocks[0]


def load_prompt(path: Path, template: str = "User Template") -> Prompt:
    """A prompt file may carry more than one user template (a step asked in rounds);
    `template` names the section to use."""
    text = read_text(path)
    version = _VERSION.search(text)
    if not version:
        raise PromptError(f"{path.name}: missing 'Version:' line")
    return Prompt(
        path=path,
        version=version.group(1).strip(),
        system=_section_block(text, "System", path),
        user_template=_section_block(text, template, path),
    )
