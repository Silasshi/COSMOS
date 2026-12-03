"""cosmos-eval: evaluate a model on the released dataset, or on a workspace built by the construction steps.

On the dataset hosted on the Hugging Face Hub:
  hub-run    one model over every question of every image; every call is on record.
  hub-score  no model: the accuracy of a model's records, on real images, on counterfactual images and on pairs.

On a workspace (the paper's settings):
  check   no model: a release list and each phenomenon package it names, against the frozen strings and the hashes.
  run     one model over every unit of a setting (or one cell of it); every call is on record.
  score   no model: the accuracy of a model's records on a setting.
  render  no model: the text a cell sends for one phenomenon.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cosmos import config

from .settings import cells as C

SETTINGS = (*C.SETTINGS, "multi-turn")


def main(argv: list[str] | None = None) -> int:
    from . import models as M

    ap = argparse.ArgumentParser(prog="cosmos-eval", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    loc = config.location_options(True)
    sub = ap.add_subparsers(dest="step", required=True)

    hub = argparse.ArgumentParser(add_help=False)
    hub.add_argument("--dataset", default="Yuhongshi/COSMOS", help="the dataset's Hub id or a local copy of it (default: %(default)s)")
    hub.add_argument("--evaluation-dir", type=Path, default=Path(config.DEFAULT_EVALUATION),
                     help="the folder the records are written to and read from (default: %(default)s)")
    hub.add_argument("--model", choices=sorted(M.MODELS), required=True)

    p = sub.add_parser("hub-run", parents=[hub], help="run a model on the dataset on the Hub")
    p.add_argument("--channel", default="", help="the channel to call the model through, if not its own")
    p.add_argument("--retry", action="store_true", help="ask again the units that failed or were cut off, with twice the cap")
    p.add_argument("--limit", type=int, default=0, help="ask at most this many images per question")
    p.add_argument("--workers", type=int, default=4, help="calls at a time")

    p = sub.add_parser("hub-score", parents=[hub], help="score a model's records on the dataset on the Hub")
    p.add_argument("--out", type=Path, help="write the report here")

    p = sub.add_parser("check", parents=[loc], help="check a release list and its packages")
    p.add_argument("--manifest", type=Path, required=True, help="the release list (a JSON file of the release lists)")

    p = sub.add_parser("run", parents=[loc], help="run a model on a setting")
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--model", choices=sorted(M.MODELS), required=True)
    p.add_argument("--setting", choices=SETTINGS, default="main")
    p.add_argument("--cell", default="", help="one cell of the setting (default: every cell)")
    p.add_argument("--channel", default="", help="the channel to call the model through, if not its own")
    p.add_argument("--batch", action="store_true", help="through the Anthropic Message Batches API at half price")
    p.add_argument("--no-wait", action="store_true", help="with --batch: submit, collect what has ended, and return")
    p.add_argument("--retry", action="store_true", help="ask again the units that failed or were cut off, with twice the cap")
    p.add_argument("--limit", type=int, default=0, help="ask at most this many units of a cell")
    p.add_argument("--workers", type=int, default=4, help="calls at a time")
    p.add_argument("--phenomena", type=Path, help="a JSON list of phen_ids: ask only these phenomena")
    p.add_argument("--pairs", type=Path, help="multi-turn: a JSON list of {id, phen_id, candidate_id, first_image}")

    p = sub.add_parser("score", parents=[loc], help="score a model's records on a setting")
    p.add_argument("--packages", type=Path, required=True, help="the folder of <phen_id>/07-phenomenon.json")
    p.add_argument("--records", type=Path, required=True, help="the folder of <setting>/<model>/<cell>/<unit>.json")
    p.add_argument("--setting", choices=[s for s in SETTINGS if s != "multi-turn"], default="main")
    p.add_argument("--model", required=True)
    p.add_argument("--out", type=Path, help="write the report here")
    p.add_argument("--chance-reps", type=int, default=0, help="random responders simulated for the chance lines")

    p = sub.add_parser("render", parents=[loc], help="print the text a cell sends for one phenomenon")
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--phen", required=True)
    p.add_argument("--setting", choices=C.SETTINGS, default="main")
    p.add_argument("--cell", default="")
    p.add_argument("--candidate", default="", help="the image (default: the first counterfactual image)")

    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if a.step in ("hub-run", "hub-score"):
        from . import hub
        rows = hub.load_rows(a.dataset)
        if a.step == "hub-run":
            hub.cmd_run(rows, a.evaluation_dir, a.model, a.dataset, a.channel, a.retry, a.limit, a.workers)
        else:
            hub.cmd_score(rows, a.evaluation_dir, a.model, a.out)
        return 0
    config.apply_location_options(a)
    if a.step == "score":
        from .score import cmd_score
        cmd_score(a.packages, a.records, a.setting, a.model, a.out, a.chance_reps)
        return 0
    ws, root = config.workspace(), config.evaluation_root()
    if a.step == "check":
        from .units import cmd_check
        cmd_check(ws, root, a.manifest)
    elif a.step == "run":
        if a.setting == "multi-turn":
            from .settings import multi_turn
            multi_turn.cmd_run(ws, root, a.manifest, a.model, a.pairs, a.channel, a.workers)
        else:
            from .run import cmd_run
            cmd_run(ws, root, a.manifest, a.model, a.setting, a.cell, a.channel, a.retry, a.limit, a.workers, a.batch, a.phenomena, not a.no_wait)
    else:
        from cosmos.io import read_json
        from cosmos.release import load_packages

        from . import units as U
        check = read_json(U.check_file(ws, root, a.manifest))
        pkg = load_packages(ws, check)[a.phen]
        card = C.load_card(ws, a.phen)
        real = U.real_candidate(pkg)
        cid = a.candidate or next(c for c, g in pkg["gold"].items() if g.get("live") and c != real)
        for cell in C.cells_of(a.setting):
            if a.cell and cell.name != a.cell:
                continue
            print(f"===== {cell.setting}/{cell.name}: {cell.description} (image {cid})\n{C.cell_text(pkg, card, cid, cell.setting, cell.name)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
