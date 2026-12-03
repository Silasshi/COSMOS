"""A sequential driver of the deduction steps for one phenomenon.

It chains the steps with the method rules that decide how far each goes:

* the phenomenon card, the expectation sheet, the candidate pool (ORIGINAL_IMAGE_BATCH candidates) and the
  screening; a phenomenon whose screening leaves no image that passes, and none that shows the
  phenomenon, gets a rescue round: the candidates pruning skipped are screened, then the pool is
  topped up and screened in full;
* the screened images, in ranking order, are read and designed (the design pre-check) until
  PRECHECK_TARGET of them pass the checks that need no further model call; of the images with an unsure
  mark at most UNSURE_TRIES are tried, every full-score image without limit; an image whose pre-check
  fails mechanically is tried PRECHECK_TRIES times in all, then set aside;
* while fewer than PRECHECK_TARGET images pass, the pool is topped up ORIGINAL_IMAGE_BATCH candidates at a time
  up to ORIGINAL_IMAGE_CAP and screened again, until every image the pre-check may try has been tried or the
  sources have nothing more;
* after the person has selected an image (`selection.json`), the change lists run on that image; an
  image whose change lists fail is appended to the reopen list and is not shown again; otherwise the
  selection becomes the design and the scene card is assembled.

`run_phenomenon` returns `(state, detail)`: "ready" (the images to select from are prepared), "dead" (the
phenomenon dies, the detail names why), "error" (a step failed; running again retries it), "card" (the scene
card is built) or "reopen" (the selected image failed its change lists).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from cosmos import config
from cosmos.ask import transport_failed
from cosmos.io import write_json
from cosmos.paths import D_PRE, F_CARD, F_EXP, F_FETCH, F_PRE, F_CHANGE_LISTS, F_DESIGN, REOPEN

from .common import (CRITERIA, EXIT_UNREACHABLE, ORIGINAL_IMAGE_BATCH, ORIGINAL_IMAGE_CAP, PRECHECK_TARGET, UNSURE_TRIES, load_candidates,
                     out_dir)
from .retrieval import unreachable_detail
from .screening import passes_screen, precheck_pool, screened, unsure_marks
from .selection import picked_entry

PRECHECK_TRIES = 2          # an image whose pre-check fails mechanically is tried this many times, then set aside
STEP_TRIES = 2              # a step that exits with an error is run once more
STEP_WAIT_S = 30            # seconds before that second try
SCREEN_JOBS = 4             # candidates screened concurrently


def _steps() -> dict:
    from .card import cmd_assemble_card
    from .change_lists import cmd_change_lists
    from .design import cmd_design
    from .image_reading import cmd_read
    from .retrieval import cmd_expect, cmd_fetch
    from .screening import cmd_screen
    from .selection import cmd_choose
    from .text_derivation import cmd_card

    return {"card": cmd_card, "expect": cmd_expect, "fetch": cmd_fetch, "screen": cmd_screen, "read": cmd_read,
            "design": cmd_design, "change-lists": cmd_change_lists, "select": cmd_choose, "assemble-card": cmd_assemble_card}


# The step functions by name; a test replaces them.
STEPS: dict = {}


def log(phen: str, msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {phen} :: {msg}", flush=True)


def run_step(phen: str, step: str, **options) -> int:
    """Run one step in this process and return its exit code (0: done). A step that ends with an error is run
    once more after STEP_WAIT_S seconds."""
    fn = (STEPS or _steps())[step]
    rc = 0
    for attempt in range(1, STEP_TRIES + 1):
        log(phen, f"{step} {' '.join(f'--{k} {v}' for k, v in options.items() if v)} (try {attempt})")
        try:
            fn(argparse.Namespace(phen=phen, **options))
            return 0
        except SystemExit as exc:
            rc = exc.code if isinstance(exc.code, int) else 1
            if not isinstance(exc.code, int) and exc.code is not None:
                log(phen, str(exc.code))
            if rc == 0:
                return 0
        except Exception as exc:                                  # a failing step is that step's error, not the run's
            rc = 1
            log(phen, f"{step} raised {exc!r}")
        if attempt < STEP_TRIES:
            time.sleep(STEP_WAIT_S)
    return rc


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


# ---------------------------------------------------------------- screening and the rescue round


def funnel_stage(r: dict) -> int:
    """How far a judged image got: how many of is_phenomenon, feature_visible, x_establishable, taken in that
    order, it scores 2 on before the first it does not."""
    n = 0
    for k in CRITERIA:
        if ((r.get("criteria") or {}).get(k) or {}).get("score") != 2:
            break
        n += 1
    return n


def judged(r: dict) -> bool:
    """The screening gave this image a judgement (it was not pruned and its call did not fail)."""
    return r.get("total") is not None and not transport_failed(r.get("check_errors") or [])


def none_shows_phenomenon(ranking: list[dict]) -> bool:
    """Some image was judged and none scores 2 on is_phenomenon."""
    stages = [funnel_stage(r) for r in ranking if judged(r)]
    return bool(stages) and max(stages) == 0


def screening(phen: str, d: Path) -> tuple[list[dict] | None, str]:
    """The ranking after the screening and, when no image passes the screen and none of the screened
    candidates shows the phenomenon, the rescue round. Returns (ranking, ""), or (None, the error)."""
    def screen(no_prune: bool = False) -> list[dict] | None:
        if run_step(phen, "screen", jobs=SCREEN_JOBS, redo=False, original_images=None, k=0, no_prune=no_prune):
            return None
        return load(d / "ranking.json") or []

    def pruned(r: list[dict]) -> bool:
        return any(str(x.get("rejected", "")).startswith("not screened") for x in r)

    fetch = load(d / F_FETCH)
    ranking = load(d / "ranking.json") or None
    # screening is kept per image, so a new screening only screens the candidates added since
    if ranking is None or len(ranking) < len(load_candidates(d)) or any(
            transport_failed(r.get("check_errors") or []) for r in ranking):
        ranking = screen(no_prune=bool(fetch.get("more")))        # a topped-up pool is screened in full
        if ranking is None:
            return None, "screen failed"
    if any(passes_screen(r) for r in ranking) or not none_shows_phenomenon(ranking):
        return ranking, ""
    if pruned(ranking):
        ranking = screen(no_prune=True)
        if ranking is None:
            return None, "screen failed"
    if any(passes_screen(r) for r in ranking):
        return ranking, ""
    room = ORIGINAL_IMAGE_CAP - len(load_candidates(d))                    # a pool never grows past the cap
    if not fetch.get("more") and room > 0 and run_step(phen, "fetch", limit=min(ORIGINAL_IMAGE_BATCH, room), more=True):
        return None, "fetch failed"
    if len(ranking) < len(load_candidates(d)) or pruned(ranking):
        ranking = screen(no_prune=True)
        if ranking is None:
            return None, "screen failed"
    return ranking, ""


# ---------------------------------------------------------------- the design pre-check


def precheck_image(phen: str, d: Path, pid: str) -> tuple[str, str]:
    """("pass" | "dead" | "error", detail) for one image: its reading, then its design and the checks code makes on it."""
    if run_step(phen, "read", original_image=pid, redo=False):
        return "error", "read failed"
    if run_step(phen, "design", original_image=pid):
        return "error", "design failed"
    sk = load(d / D_PRE / pid / F_DESIGN)
    if sk.get("verdict") == "mechanical-unresolved":
        return "error", "design mechanical-unresolved"
    if sk.get("verdict") != "designable":
        return "dead", f"{sk.get('death')}: {sk.get('reason', '')}"
    return "pass", "passed the checks before the selection; the change lists run if it is picked"


def precheck(phen: str, d: Path) -> dict:
    """Read and design the screened images in ranking order until PRECHECK_TARGET pass (precheck_pool limits
    those with an unsure mark to UNSURE_TRIES). Results: precheck.json, {image: {state, detail, tries, when}}."""
    f = d / F_PRE
    results = load(f)
    for r in precheck_pool(screened(d), results):
        if sum(1 for v in results.values() if v["state"] == "pass") >= PRECHECK_TARGET:
            break
        pid = r["original_image_id"][:16]
        prev = results.get(pid, {})
        tries = prev.get("tries", 1 if prev.get("state") == "error" else 0)
        if prev.get("state") in ("pass", "dead") or tries >= PRECHECK_TRIES:
            continue
        while True:
            state, detail = precheck_image(phen, d, pid)
            tries += 1
            if state != "error" or tries >= PRECHECK_TRIES:
                break
        results[pid] = {"state": state, "detail": detail, "tries": tries,
                        "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        write_json(f, results)
    return results


def prepare(phen: str) -> tuple[str, str]:
    """Everything up to the images a person selects from: ("ready" | "dead" | "error", detail)."""
    d = out_dir(config.workspace(), phen)
    try:
        if not (d / F_CARD).exists() and run_step(phen, "card"):
            return "error", "phenomenon card failed"
        card = load(d / F_CARD)
        if card.get("verdict") != "designable":
            if card.get("verdict") == "mechanical-unresolved":
                return "error", "phenomenon card mechanical-unresolved"
            return "dead", f"{card.get('death')}: {card.get('payload', {}).get('reason', '')}"
        if not (d / F_EXP).exists() and run_step(phen, "expect"):
            return "error", "expect failed"
        if not (d / "candidates.jsonl").exists():
            rc = run_step(phen, "fetch", limit=ORIGINAL_IMAGE_BATCH, more=False)
            if rc and rc != EXIT_UNREACHABLE:
                return "error", "fetch failed"
        fetch = load(d / F_FETCH)
        if fetch.get("unreachable"):
            return "error", f"fetch: {unreachable_detail(fetch)}"
        ranking, why = screening(phen, d)
        if ranking is None:
            return "error", why
        while True:
            # screening is kept per image, so a new screening only screens the candidates added since
            if len(load(d / "ranking.json") or []) < len(load_candidates(d)) and run_step(
                    phen, "screen", jobs=SCREEN_JOBS, redo=False, original_images=None, k=0, no_prune=False):
                return "error", "screen failed"
            if not screened(d):
                return "dead", "no-original-image (no candidate passes the screen)"
            results = precheck(phen, d)
            n = len(load_candidates(d))
            if sum(1 for v in results.values() if v["state"] == "pass") >= PRECHECK_TARGET or n >= ORIGINAL_IMAGE_CAP:
                break
            passing = screened(d)
            unsure_tried = sum(1 for r in passing if unsure_marks(r) and r["original_image_id"][:16] in results)
            full_score_tried = all(r["original_image_id"][:16] in results for r in passing if not unsure_marks(r))
            if unsure_tried >= UNSURE_TRIES and full_score_tried:
                break          # the images with an unsure mark it may try are spent, and every full-score image is tried
            if run_step(phen, "fetch", limit=min(ORIGINAL_IMAGE_BATCH, ORIGINAL_IMAGE_CAP - n), more=True):
                return "error", "fetch failed"
            if len(load_candidates(d)) == n:
                break          # the sources have nothing more
        passed = [pid for pid, v in results.items() if v["state"] == "pass"]
        if not passed:
            if any(v["state"] == "error" for v in results.values()):
                return "error", "design pre-check failed mechanically"
            return "dead", "no-original-image (no image passes the design pre-check)"
        return "ready", f"{len(passed)} images with a final design"
    except Exception as exc:
        return "error", f"EXCEPTION {exc!r}"


# ---------------------------------------------------------------- after the selection


def record_reopen(d: Path, ans: dict, pid: str, rs: dict) -> None:
    """Append the failed pick to the reopen list once (the same answer read again adds nothing): the phenomenon,
    the image and its rank, who picked it and when, the death or the error, and why."""
    path = d.parents[1] / REOPEN
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    if any((e.get("phen_id"), e.get("original_image"), e.get("submitted")) == (d.name, pid, ans.get("submitted"))
           for e in map(json.loads, filter(None, lines))):
        return
    failed = {"failure": "death", "death": rs.get("death", "")} if not rs.get("check_errors") else \
        {"failure": "error", "error": "mechanical-unresolved"}
    why = "; ".join(rs.get("check_errors") or rs.get("real_check") or []) or \
        "; ".join(f"{k} {v}" for k, v in (rs.get("demoted") or {}).items())
    entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "phen_id": d.name, "phenomenon": ans.get("phenomenon", ""),
             "original_image": pid, "rank": ans.get("pick"), "reviewer": ans.get("reviewer", ""), "submitted": ans.get("submitted", ""),
             **failed, "reason": why[:2000]}
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def design(phen: str) -> tuple[str, str]:
    """After the selection: the change lists of the selected image, then the selection becomes the design and
    the scene card is assembled. ("card" | "dead" | "reopen" | "error", detail)."""
    d = out_dir(config.workspace(), phen)
    try:
        ans = load(d / "selection.json")
        if not ans or ans.get("pick") is None:
            return "error", "no image selected"
        if int(ans["pick"]) == 0:
            return "dead", "no-original-image (human selection)" + (f": {ans['none_reason']}" if ans.get("none_reason") else "")
        entry = picked_entry(d, ans)
        if entry is None:
            return "error", "the pick is not in the ranking"
        pid = entry["original_image_id"][:16]
        rs = load(d / D_PRE / pid / F_CHANGE_LISTS) or None
        if rs is None or transport_failed(rs.get("check_errors") or []):
            if run_step(phen, "change-lists", original_image=pid):
                return "error", "change-lists failed"
            rs = load(d / D_PRE / pid / F_CHANGE_LISTS) or {}
        if transport_failed(rs.get("check_errors") or []):
            return "error", "change-lists: the call failed outside the model"
        if rs.get("verdict") != "designable":
            record_reopen(d, ans, pid, rs)
            return "reopen", f"selected image failed its change lists ({rs.get('death') or 'mechanical-unresolved'}); waiting to be reopened"
        if run_step(phen, "select", pick=""):
            return "error", "select failed"
        if run_step(phen, "assemble-card"):
            return "error", "assemble-card failed"
        return "card", "scene card built"
    except Exception as exc:
        return "error", f"EXCEPTION {exc!r}"


def run_phenomenon(phen: str) -> tuple[str, str]:
    """One phenomenon through the steps: everything up to the images to select from, and, once
    `selection.json` holds the selection, the change lists, the design and the scene card."""
    state, detail = prepare(phen)
    if state != "ready":
        return state, detail
    d = out_dir(config.workspace(), phen)
    if (d / "selection.json").exists():
        return design(phen)
    return state, detail
