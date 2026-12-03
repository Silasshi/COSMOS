"""cosmos-deduce: the deduction steps, one phenomenon and one step at a time.

Every step writes its JSON payload, the raw model calls and the machine-check report into
`<workspace>/scene-design/runs/<phen_id>/`:

    cosmos-deduce card          --phen "Rainbow"                      phenomenon card (text-based derivation)
    cosmos-deduce expect        --phen "Rainbow"                      expectation sheet
    cosmos-deduce fetch         --phen "Rainbow" [--limit 40] [--more]  candidate pool
    cosmos-deduce add-original-image     --phen "Rainbow" --original-image f.jpg --record f.licensing.json
    cosmos-deduce screen        --phen "Rainbow" [--jobs 4] [--original-images <id16> ...]
    cosmos-deduce read          --phen "Rainbow" --original-image <id16>
    cosmos-deduce design        --phen "Rainbow" --original-image <id16>       design of one original image
    cosmos-deduce change-lists  --phen "Rainbow" --original-image <id16>       change lists of the selected image
    cosmos-deduce select        --phen "Rainbow" [--pick <rank|id>]   the pick becomes the design
    cosmos-deduce assemble-card --phen "Rainbow"                      scene card
    cosmos-deduce render <step> --phen "Rainbow" [--original-image <id16>]     print the filled user text of the
                                                                      step's calls without calling a model

A machine-check failure is re-asked with the check errors attached, up to three attempts; a third failure is
recorded as `mechanical-unresolved` and the last answer is kept so that the stubborn failure is visible.
Semantic judgments are never checked to a fixed answer: the steps that write never grade their own output;
what code can derive (which forms may be drawn, whether the values of x are enough, whether the real form
explains the image, whether a change list carries out its form) is derived by code.

Model calls go through the channels of `cosmos.providers`, each started fresh for every call and given
nothing but the step's own prompt.
"""

from __future__ import annotations

import argparse
import sys

from cosmos import config

from .common import ORIGINAL_IMAGE_BATCH, PRUNE_AFTER, step_dir

RENDER_STEPS = ("card", "expect", "screen", "read", "design", "change-lists")


def cmd_render(args) -> None:
    from .change_lists import change_list_calls
    from .design import design_calls
    from .image_reading import read_calls
    from .retrieval import expect_calls
    from .screening import screen_calls
    from .text_derivation import card_calls

    calls = {"card": card_calls, "expect": expect_calls, "screen": screen_calls, "read": read_calls,
             "design": design_calls, "change-lists": change_list_calls}[args.step]
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    for call in calls(ws, d, row, args):
        print(f"=== {call.label}  ({call.prompt_file.name}, {call.template})")
        print(call.user_text())


def build_parser() -> argparse.ArgumentParser:
    from .card import cmd_assemble_card
    from .change_lists import cmd_change_lists
    from .design import cmd_design
    from .image_reading import cmd_read
    from .retrieval import cmd_add_original_image, cmd_expect, cmd_fetch
    from .screening import cmd_screen
    from .selection import cmd_choose
    from .text_derivation import cmd_card

    ap = argparse.ArgumentParser(prog="cosmos-deduce", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    loc = config.location_options(False)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("card", cmd_card), ("expect", cmd_expect), ("fetch", cmd_fetch), ("add-original-image", cmd_add_original_image),
                     ("screen", cmd_screen), ("read", cmd_read), ("design", cmd_design), ("change-lists", cmd_change_lists),
                     ("select", cmd_choose), ("assemble-card", cmd_assemble_card), ("render", cmd_render)):
        p = sub.add_parser(name, parents=[loc])
        if name == "render":
            p.add_argument("step", choices=RENDER_STEPS)
        p.add_argument("--phen", required=True, help="phen_id, or the phenomenon name as in pair.csv")
        if name == "fetch":
            p.add_argument("--limit", type=int, default=ORIGINAL_IMAGE_BATCH)
            p.add_argument("--more", action="store_true", help="keep the pool and add up to --limit new candidates")
        if name == "add-original-image":
            p.add_argument("--original-image", required=True, help="local image file")
            p.add_argument("--record", required=True, help="its licensing record (JSON)")
        if name in ("screen", "read"):
            p.add_argument("--redo", action="store_true", help="redo images that already have a result")
        if name in ("screen", "render"):
            p.add_argument("--original-images", nargs="+", metavar="ID",
                           help="only these images (16-character ids or full ids); for screen, every other image keeps its "
                                "record and the whole pool is ranked again")
        if name == "screen":
            p.add_argument("--k", type=int, default=10, help="how many of the ranking to print")
            p.add_argument("--jobs", type=int, default=4, help="candidates screened concurrently")
            p.add_argument("--no-prune", action="store_true",
                           help=f"screen every candidate, also those after the first {PRUNE_AFTER} of a query that show something else")
        if name in ("read", "design", "change-lists"):
            p.add_argument("--original-image", required=True, help="16-character id of the original image")
        if name == "render":
            p.add_argument("--original-image", default="", help="16-character id of the original image (read, design, change-lists)")
        if name == "select":
            p.add_argument("--pick", default="", help="rank number or image id prefix, for a run without a selection page")
        p.set_defaults(fn=fn)
    return ap


def main(argv: list[str] | None = None) -> int:
    # Console output carries file titles in any script; never let a legacy code page kill a run.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    config.apply_location_options(args)
    args.fn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
