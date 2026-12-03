import pytest

from cosmos.prompts import PromptError, load_prompt

SAMPLE = """# Sample

Version: v9.9 (2026-01-01)

## System

```
You are a judge.
```

## User Template

```
Title: {{title}}
Body: {{body}}
```
"""


def write(tmp_path, text):
    path = tmp_path / "sample.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_and_fill(tmp_path):
    prompt = load_prompt(write(tmp_path, SAMPLE))
    assert prompt.version == "v9.9 (2026-01-01)"
    assert prompt.system == "You are a judge."
    filled = prompt.fill(title="T", body="B")
    assert filled == "Title: T\nBody: B"
    assert len(prompt.sha256()) == 64


def test_missing_version(tmp_path):
    with pytest.raises(PromptError, match="Version"):
        load_prompt(write(tmp_path, SAMPLE.replace("Version:", "Ver:")))


def test_missing_section(tmp_path):
    with pytest.raises(PromptError, match="User Template"):
        load_prompt(write(tmp_path, SAMPLE.replace("## User Template", "## User")))


def test_slot_mismatch_both_ways(tmp_path):
    prompt = load_prompt(write(tmp_path, SAMPLE))
    with pytest.raises(PromptError, match="slots"):
        prompt.fill(title="T")
    with pytest.raises(PromptError, match="slots"):
        prompt.fill(title="T", body="B", extra="E")


def test_slot_values_are_data_never_rescanned(tmp_path):
    prompt = load_prompt(write(tmp_path, SAMPLE))
    filled = prompt.fill(title="{{body}}", body="B")
    # The literal braces from the title value survive; they are not
    # re-substituted by the later slot.
    assert filled == "Title: {{body}}\nBody: B"


