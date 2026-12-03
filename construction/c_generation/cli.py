"""cosmos-generate: step c, image generation.

  instruction   write the editing instruction of every gold version of a phenomenon
  base          scale the original image to the working base
  estimate      the images still to draw and their cost
  edit          draw one image of every gold version
  causal-chain  write the causal chain line of every version
  judge         the VLM as judge on every live image (--report: the counts)
  blind-read    read every live image blind and classify it
  redraw        draw again every image the image check did not call drawn (--report: the counts)
  promote       put passed redraws in place
  recheck       the image check in force on images in place and on those a failed loop drew
  pick          pass a version whose loops failed with one image
  amend         the author's fix of a version's change list
  image-check   run | summary of the image check of the released images
  render        print the text a model call would be sent, without the call
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cosmos import config
from cosmos.io import read_json, read_json_or_none


def _phenomenon(p: argparse.ArgumentParser, required: bool = False) -> None:
    p.add_argument("--phenomenon", nargs="+" if required else "*", default=[], required=required,
                   metavar="PHEN_ID", help="the phenomenon id(s)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="cosmos-generate", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    loc = config.location_options(True)
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("instruction", parents=[loc], help="write the editing instructions")
    _phenomenon(p, True)
    p.add_argument("--redo", action="store_true", help="write the instructions again (the old ones move to attempts/)")
    p.add_argument("--reassemble", action="store_true",
                   help="assemble the strings again from the stored reply under the current frozen pieces, without a call")
    for name in ("base", "estimate", "edit", "causal-chain"):
        _phenomenon(sub.add_parser(name, parents=[loc]), True)

    for name in ("judge", "blind-read"):
        p = sub.add_parser(name, parents=[loc])
        _phenomenon(p)
        p.add_argument("--workers", type=int, default=8)
        if name == "judge":
            p.add_argument("--report", action="store_true", help="print the counts instead of judging")

    p = sub.add_parser("redraw", parents=[loc], help="draw again every image the image check did not call drawn")
    _phenomenon(p)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--max-usd", type=float, help="spend at most this much on images in this run")
    p.add_argument("--minutes", type=float, default=0, help="end within this many minutes")
    p.add_argument("--retry-failed", action="store_true", help="give a version whose loop used every round a new loop")
    p.add_argument("--again", nargs="*", default=[], help="<phen_id>/<candidate> of versions that get one more loop")
    p.add_argument("--finding", default="", help="the finding to redraw the one --again version from, '<verdict>: <what was seen>'")
    p.add_argument("--allow-removal", action="store_true", help="a rewrite may name a removal (the removal verbs are not banned)")
    p.add_argument("--report", action="store_true", help="print the counts instead of redrawing")

    p = sub.add_parser("promote", parents=[loc], help="put passed redraws in place")
    _phenomenon(p, True)
    p.add_argument("--by", required=True)
    p.add_argument("--why", required=True)
    p.add_argument("--accepted-by", default="", help="who accepted the new images of a phenomenon whose review is read back")

    p = sub.add_parser("recheck", parents=[loc], help="the image check in force on images in place and on those a failed loop drew")
    _phenomenon(p, True)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--minutes", type=float, default=0)

    p = sub.add_parser("pick", parents=[loc], help="pass a version whose loops failed with one image they drew")
    _phenomenon(p, True)
    p.add_argument("--candidate", required=True, help="the version")
    p.add_argument("--image", required=True, help="the image, its file in the phenomenon's image folder")
    p.add_argument("--by", required=True)
    p.add_argument("--why", required=True)
    p.add_argument("--over-check", action="store_true", help="the author accepts the image over the image check")

    p = sub.add_parser("amend", parents=[loc], help="the author's fix of one version's change list")
    _phenomenon(p, True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--ops", type=Path, required=True,
                   help='a JSON file: a list of operations, or {"ops": [...], "fields": {...}, "arrow": {"en": ..., "rl": ...}}')
    p.add_argument("--by", required=True)
    p.add_argument("--why", required=True)

    p = sub.add_parser("image-check", parents=[loc], help="the image check of the released images")
    p.add_argument("action", choices=("run", "summary"))
    p.add_argument("--out", type=Path, required=True, help="the folder the records go to (outside the dataset workspace)")
    p.add_argument("--check", type=Path, nargs="+", required=True,
                   help="the release check files naming the phenomena whose images are looked at")
    p.add_argument("--checker", nargs="+", default=["opus", "sol"], choices=("opus", "sol"), help="the checkers to run")
    _phenomenon(p)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--minutes", type=float, default=0, help="run: start no call after this many minutes")

    p = sub.add_parser("render", parents=[loc], help="print the text a model call would be sent")
    p.add_argument("what", choices=("instruction", "judge"))
    _phenomenon(p, True)
    p.add_argument("--candidate", help="judge: the version")
    return ap


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = build_parser()
    a = ap.parse_args(argv)
    config.apply_location_options(a)
    ws = config.workspace()
    cmd = a.command

    if cmd in ("instruction", "base", "estimate", "edit", "causal-chain", "render"):
        from . import causal_chain, editing, instruction, judge
        for phen in a.phenomenon:
            if cmd == "instruction":
                instruction.cmd_instruction(ws, phen, a.redo, a.reassemble)
            elif cmd == "base":
                editing.cmd_base(ws, phen)
            elif cmd == "estimate":
                print(json.dumps(editing.estimate(ws, phen), indent=1))
            elif cmd == "edit":
                try:
                    editing.cmd_edit(ws, phen)
                except editing.Stop as exc:
                    sys.exit(f"stopped: {exc}")
            elif cmd == "causal-chain":
                causal_chain.chains(ws, phen)
            elif a.what == "instruction":
                print(instruction.render(ws, phen))
            else:
                if not a.candidate:
                    ap.error("render judge needs --candidate")
                row = read_json_or_none(judge.blind_dir(ws, phen) / a.candidate / "solver.json")
                print(judge.render(ws, phen, a.candidate, row))
    elif cmd == "judge":
        from . import judge
        if a.report:
            judge.cmd_report(ws, a.phenomenon)
        else:
            judge.cmd_judge(ws, a.phenomenon, a.workers)
    elif cmd == "blind-read":
        from . import blind_reading
        blind_reading.cmd_read(ws, a.phenomenon, a.workers)
    elif cmd == "redraw":
        from . import redraw
        if a.report:
            redraw.cmd_report(ws, a.phenomenon)
        else:
            if a.max_usd is None:
                ap.error("redraw needs --max-usd")
            if a.finding and (len(a.again) != 1 or ": " not in a.finding):
                ap.error("--finding needs one --again version and the form '<verdict>: <what was seen>'")
            redraw.cmd_run(ws, a.phenomenon, a.workers, a.max_usd, a.retry_failed, a.minutes, a.again, a.finding, a.allow_removal)
    elif cmd == "promote":
        from . import redraw
        for phen in a.phenomenon:
            redraw.promote(ws, phen, a.by, a.why, a.accepted_by)
    elif cmd == "recheck":
        from . import redraw
        redraw.cmd_recheck(ws, a.phenomenon, a.workers, a.minutes)
    elif cmd == "pick":
        from . import redraw
        if len(a.phenomenon) != 1:
            ap.error("pick needs exactly one --phenomenon")
        redraw.pick(ws, a.phenomenon[0], a.candidate, a.image, a.by, a.why, a.over_check)
    elif cmd == "amend":
        from . import redraw
        if len(a.phenomenon) != 1:
            ap.error("amend needs exactly one --phenomenon")
        spec = read_json(a.ops)                     # a list of ops, or {"ops", "fields", "arrow"}
        spec = spec if isinstance(spec, dict) else {"ops": spec}
        redraw.amend(ws, a.phenomenon[0], a.candidate, spec.get("ops", []), a.by, a.why, spec.get("fields"), spec.get("arrow"))
    elif cmd == "image-check":
        from . import image_check
        if a.out.resolve().is_relative_to(ws.resolve()):
            sys.exit("--out is inside the dataset workspace; the image check writes only into the evaluation folder")
        a.out.mkdir(parents=True, exist_ok=True)
        if a.action == "run":
            return image_check.cmd_run(ws, a.check, a.out, a.checker, a.phenomenon, a.workers, a.minutes)
        image_check.cmd_summary(ws, a.check, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
