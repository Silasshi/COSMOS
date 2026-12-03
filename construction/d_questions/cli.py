"""cosmos-questions: the steps of question design, one phenomenon at a time after its images were reviewed.

  distractors     the two distractor laws and the review of the context, in one call that sees the accepted images
  options         the form statements from the frozen templates, and the distractor phrases in one call
  assemble        the phenomenon's package, with no model call
  run             the three steps for every accepted phenomenon (--phen to limit), --workers at a time
  drop-option     the author drops a form option (--phen, --candidate, --by, --why)
  waive           the author waives the form statements' length check (--phen, --check form-length, --by, --why)
  revise-context  the author revises or removes context sentences (--phen, --changes <file.json>, --by, --why)
  release         the release lists: `release <n>` writes list n, `release version <v>` writes version v
  render          print the text of the three questions as the assembled phenomenon holds it (--phen, --question)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cosmos import config
from cosmos.io import read_json

from . import common as c
from .assembly import cmd_assemble, cmd_drop_option, cmd_revise_context, cmd_run, cmd_waive
from .distractors import cmd_distractors
from .options import cmd_options


def render(ws: Path, phen_id: str, question: str | None = None) -> str:
    """The text of the questions of an assembled phenomenon, read from its package."""
    pkg = read_json(c.phenomenon_file(ws, phen_id))
    if pkg.get("state") != "assembled":
        raise SystemExit(f"{phen_id}: its package is {pkg.get('state')}; nothing to render")
    keys = [question] if question else list(c.QUESTIONS)
    return "\n\n==========\n\n".join(pkg["text"][q] for q in keys)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cosmos-questions", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 parents=[config.location_options(True)])
    ap.add_argument("step", choices=["distractors", "options", "assemble", "run", "drop-option", "waive", "revise-context", "release", "render"])
    ap.add_argument("rest", nargs="*", help="release: <n>, or version <v>")
    ap.add_argument("--phen", nargs="*", default=[], help="the phenomenon's pair.csv id (run: any number, or none for every accepted one)")
    ap.add_argument("--redo", action="store_true", help="do the step again (its earlier output moves to attempts/)")
    ap.add_argument("--workers", type=int, default=2, help="run: phenomena at a time")
    ap.add_argument("--candidate", help="drop-option: the candidate id")
    ap.add_argument("--check", help="waive: the check, form-length")
    ap.add_argument("--changes", help="revise-context: a JSON file, the list of changes")
    ap.add_argument("--by", help="drop-option, waive, revise-context, release version: who decided")
    ap.add_argument("--why", help="drop-option, waive, revise-context, release version: why")
    ap.add_argument("--add-batch", action="store_true", help="release version: add one new list of the phenomena no list names yet")
    ap.add_argument("--base", type=int, help="release version: the version whose lists are read (default: the one before)")
    ap.add_argument("--question", choices=list(c.QUESTIONS), help="render: one question")
    a = ap.parse_args(argv)
    config.apply_location_options(a)
    ws = config.workspace()
    if a.step == "run":
        if a.redo and not a.phen:
            ap.error("run --redo needs --phen")
        cmd_run(ws, a.phen, a.workers, a.redo)
    elif a.step == "revise-context":
        if len(a.phen) != 1 or not (a.by and a.why and a.changes):
            ap.error("revise-context needs one --phen, --changes, --by and --why")
        cmd_revise_context(ws, a.phen[0], json.loads(Path(a.changes).read_text(encoding="utf-8")), a.by, a.why)
    elif a.step in ("drop-option", "waive"):
        if len(a.phen) != 1 or not (a.by and a.why) or not (a.candidate if a.step == "drop-option" else a.check):
            ap.error(f"{a.step} needs one --phen, --by, --why and " + ("--candidate" if a.step == "drop-option" else "--check"))
        if a.step == "drop-option":
            cmd_drop_option(ws, a.phen[0], a.candidate, a.by, a.why)
        else:
            cmd_waive(ws, a.phen[0], a.check, a.by, a.why)
    elif a.step == "release":
        from . import release_lists

        if a.rest[:1] == ["version"] and len(a.rest) == 2 and a.rest[1].isdigit():
            if not (a.by and a.why):
                ap.error("release version <v> needs --by and --why")
            release_lists.version(ws, int(a.rest[1]), a.by, a.why, a.add_batch, a.base)
        elif len(a.rest) == 1 and a.rest[0].isdigit():
            release_lists.build(ws, int(a.rest[0]))
        else:
            ap.error("release takes a list number, or version <v>")
    elif len(a.phen) != 1:
        ap.error(f"{a.step} takes exactly one --phen")
    elif a.step == "render":
        print(render(ws, a.phen[0], a.question))
    else:
        {"distractors": cmd_distractors, "options": cmd_options, "assemble": cmd_assemble}[a.step](ws, a.phen[0], a.redo)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
