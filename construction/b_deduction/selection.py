"""Selecting the original image: the pick becomes the design.

The pick is a rank or an image id, or `selection.json` (`pick`, `none_reason`) written by the selection
page; the design and the change lists of that image are copied to the phenomenon folder.
"""

from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

from cosmos import config
from cosmos.io import need, read_json, write_json
from cosmos.paths import D_PRE, F_PRE, F_CHANGE_LISTS, F_DESIGN

from .common import PRECHECK_TARGET, step_dir


def precheck_state(d: Path) -> dict:
    return read_json(d / F_PRE) if (d / F_PRE).exists() else {}


def shown_original_images(d: Path) -> list[str]:
    """The images a person is shown: those that passed the design pre-check, in ranking order,
    at most PRECHECK_TARGET."""
    state = precheck_state(d)
    ranking = read_json(d / "ranking.json") if (d / "ranking.json").exists() else []
    return [r["original_image_id"][:16] for r in ranking if state.get(r["original_image_id"][:16], {}).get("state") == "pass"][:PRECHECK_TARGET]


def selectable_original_images(d: Path) -> list[str]:
    """The images a person is shown: shown_original_images less those whose change lists failed after they were selected
    (their 04-change-lists.json is not designable); an image that failed is not shown again."""
    out = []
    for pid in shown_original_images(d):
        f = d / D_PRE / pid / F_CHANGE_LISTS
        if not f.exists() or read_json(f).get("verdict") == "designable":
            out.append(pid)
    return out


def picked_entry(d: Path, answers: dict) -> dict | None:
    """The ranking entry of the image a person picked (selection.json gives its rank), or None."""
    return next((r for r in need(d / "ranking.json", "ranking") if r["rank"] == int(answers["pick"])), None)


def cmd_choose(args) -> None:
    """The person's pick (selection.json), or --pick <rank|id16> for a run without a selection page: the
    design of the image (its design from the pre-check and its change lists, run after the pick)
    becomes the design of the phenomenon. Nothing goes back to the person."""
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    ranking = need(d / "ranking.json", "ranking")
    answers = read_json(d / "selection.json") if (d / "selection.json").exists() and not args.pick else None
    if answers:
        if int(answers.get("pick") or 0) == 0:
            write_json(d / "original-image.json", {"verdict": "no-original-image (human selection)", "reviewer": answers.get("reviewer", ""),
                                          "reason": answers.get("none_reason", "")})
            sys.exit("human selection: none of the images -> no original image")
        entry = picked_entry(d, answers)
        decided_by = "human"
    else:
        if not args.pick:
            sys.exit("no selection.json with a pick; pass --pick <rank|id16>")
        entry = next((r for r in ranking if str(r["rank"]) == args.pick or r["original_image_id"].startswith(args.pick)), None)
        decided_by = "given (--pick)"
    if entry is None:
        sys.exit("pick not found in the ranking")
    pid = entry["original_image_id"][:16]
    w = d / D_PRE / pid
    state = precheck_state(d).get(pid, {}).get("state")
    if state != "pass":
        sys.exit(f"the picked original image {pid} has no passing design pre-check (state {state!r})")
    reasoned = read_json(w / F_CHANGE_LISTS).get("verdict") if (w / F_CHANGE_LISTS).exists() else "not run"
    if reasoned != "designable":
        sys.exit(f"the picked original image {pid} has no designable change lists ({reasoned}); run change-lists --original-image {pid} first")
    for f in (F_DESIGN, F_CHANGE_LISTS):
        shutil.copy(w / f, d / f)
    original_image = read_json(w / "original-image.json")
    original_image["human_decision"] = {"picked_rank": entry["rank"], "original_image": pid, "decided_by": decided_by,
                               "reviewer": (answers or {}).get("reviewer", ""), "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    write_json(d / "original-image.json", original_image)
    print(f"base original image = rank {entry['rank']} ({pid}, {decided_by}); its pre-check design is the design")
