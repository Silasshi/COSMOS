"""Text is read with LF line endings: a checkout that translated them reads the same as one that did not."""

from cosmos import mdblocks
from cosmos.prompts import load_prompt
from cosmos.textio import read_text

PROMPT = "Version: 1.0\n\n## System\n\n```\nBe brief.\n```\n\n## User Template\n\n```\nAsk about {{thing}}.\nThen stop.\n```\n"


def test_crlf_is_read_as_lf(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes(b"one\r\ntwo\r\n")
    assert read_text(f) == "one\ntwo\n"


def test_a_markdown_file_with_crlf_parses_like_one_with_lf(tmp_path):
    lf, crlf = tmp_path / "lf.md", tmp_path / "crlf.md"
    lf.write_bytes(("---\nkind: x\n---\n\n## A\n\n```\nline one\nline two\n```\n").encode())
    crlf.write_bytes(("---\nkind: x\n---\n\n## A\n\n```\nline one\nline two\n```\n").replace("\n", "\r\n").encode())
    assert mdblocks.load_md(lf) == mdblocks.load_md(crlf)
    assert mdblocks.fenced(mdblocks.load_md(crlf)[1], "A", crlf) == "line one\nline two"


def test_a_prompt_file_with_crlf_loads_like_one_with_lf(tmp_path):
    lf, crlf = tmp_path / "lf.md", tmp_path / "crlf.md"
    lf.write_bytes(PROMPT.encode())
    crlf.write_bytes(PROMPT.replace("\n", "\r\n").encode())
    a, b = load_prompt(lf), load_prompt(crlf)
    assert a.system == b.system and a.user_template == b.user_template == "Ask about {{thing}}.\nThen stop."
    assert a.sha256() == b.sha256()
