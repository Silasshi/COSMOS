"""cosmos-review: the human steps of construction.

  select-page   write the page for selecting the original image of one phenomenon (--phen, --out)
  select        record the reviewer's pick as selection.json (--phen, --answers <file.json>)
  review-sheet  write the sheet of the original image and every edited version, and print the question asked
  pull          read the person's answers of the image review into the review record (--phen, --answers <file.json>)
  hold          the author holds one version against the person's answer (--phen, --variant, --by, --why)
  accept        the author accepts one version against the person's answer, or (without --variant) the whole
                phenomenon without a review (--phen, --by, --why)
  key-page      write the data of the author's page: one record per assembled phenomenon
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cosmos import config
from cosmos.paths import Workspace

from . import image_review as ir
from . import key_review_page, selection_page


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cosmos-review", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 parents=[config.location_options(False)])
    ap.add_argument("step", choices=["select-page", "select", "review-sheet", "pull", "hold", "accept", "key-page"])
    ap.add_argument("--phen", help="the phenomenon's pair.csv id")
    ap.add_argument("--out", help="select-page: the HTML file to write (default: <run folder>/selection.html)")
    ap.add_argument("--answers", help="select, pull: the answers file, JSON")
    ap.add_argument("--reviewer", default="", help="select, pull: a label for who answered (optional)")
    ap.add_argument("--variant", help="hold, accept: the candidate id of the version")
    ap.add_argument("--by", help="hold, accept: who decided")
    ap.add_argument("--why", help="hold, accept: why")
    a = ap.parse_args(argv)
    config.apply_location_options(a)
    ws = config.workspace()
    if a.step == "key-page":
        key_review_page.build(ws)
        return 0
    if not a.phen:
        ap.error(f"{a.step} needs --phen")
    answers = json.loads(Path(a.answers).read_text(encoding="utf-8")) if a.answers else None
    if a.step == "select-page":
        run = Workspace(ws).run(a.phen)
        print(selection_page.write_page(run, Path(a.out) if a.out else run / "selection.html"))
    elif a.step == "select":
        if answers is None:
            ap.error("select needs --answers")
        selection_page.record_pick(Workspace(ws).run(a.phen), answers, a.reviewer)
    elif a.step == "review-sheet":
        print(ir.review_sheet(ws, a.phen))
        print(f"{ir.FAILS_QUESTION}\n{ir.FAILS_NOTE}")
    elif a.step == "pull":
        if answers is None:
            ap.error("pull needs --answers")
        ir.pull(ws, a.phen, answers, a.reviewer)
    elif not (a.by and a.why):
        ap.error(f"{a.step} needs --by and --why")
    elif a.step == "hold":
        if not a.variant:
            ap.error("hold needs --variant")
        ir.hold_version(ws, a.phen, a.variant, a.by, a.why)
    elif a.variant:
        ir.accept_version(ws, a.phen, a.variant, a.by, a.why)
    else:
        ir.accept_scene(ws, a.phen, a.by, a.why)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
