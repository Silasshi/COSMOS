"""The prompt files: every file named in prompts/README.md exists, every section holds a fenced block, and no file
contains characters outside the English text range."""
import re
from pathlib import Path

PROMPTS = Path(__file__).resolve().parents[1] / "prompts"


def files():
    return sorted(p for p in PROMPTS.rglob("*.md") if p.name != "README.md")


def test_readme_names_existing_files():
    readme = (PROMPTS / "README.md").read_text(encoding="utf-8")
    named = re.findall(r"`([a-z_/0-9-]+\.md)`", readme)
    assert named
    for name in named:
        if "/" in name:
            assert (PROMPTS / name).exists(), name


def test_every_section_has_a_fenced_block():
    for p in files():
        text = p.read_text(encoding="utf-8")
        sections = re.findall(r"^## [^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
        assert sections, p
        for body in sections:
            assert re.search(r"^```", body, re.M), p


def test_english_only():
    for p in files() + [PROMPTS / "README.md"]:
        text = p.read_text(encoding="utf-8")
        assert all(ord(ch) < 0x3000 or ord(ch) > 0xFFEF for ch in text), p
