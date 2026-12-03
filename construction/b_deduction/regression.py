"""Run the regression set: every entry through the deduction steps from the phenomenon card on, with its
fixed original image (no image search, no selection page), then check the reference answers.

Any change to a prompt or a machine check is run here before a new batch; the result must not be worse than
the previous report. The set lives in the workspace: `<workspace>/scene-design/regression/set.json`, one entry
per phenomenon:
  {"phen_id", "phenomenon", "original image": {"file": <path under the workspace>, "candidate": <its record>},
   "checks": [{"what", "confirmed", "kind", ...}]}
Check kinds: path-contains / path-equals (a value in a step's output file), menu-subtype-eligible
(the eligibility code derived for a menu subtype), outcome-in (card | dead-card | dead-original-image | error),
no-card-or-route-not (no card, or the card's x route is not of the given source), death-not (the
original image did not die of any of the given deaths).
Reports go to `scene-design/regression/report-<UTC stamp>.json`.

Usage: python -m construction.b_deduction.regression [phen_id ...] [--keep]   (--keep reuses step outputs already there)
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from cosmos import config
from cosmos.io import read_json, write_json
from cosmos.paths import D_PRE, F_CARD, F_EXP, F_PRE, F_CHANGE_LISTS, F_SCENE, F_DESIGN
from cosmos.prompts import load_prompt

from .common import PROMPTS, norm, runs_dir
from .pipeline import run_step
from .screening import passes_screen


def step(phen: str, name: str, **options) -> int:
    code = run_step(phen, name, **options)
    print(f"  {name} {' '.join(f'--{k} {v}' for k, v in options.items() if v)} -> exit {code}", flush=True)
    return code


def setup(ws: Path, e: dict, keep: bool) -> Path:
    d = runs_dir(ws) / e["phen_id"]
    if d.exists() and not keep:
        dst = ws / "scene-design" / "regression" / "previous" / f"{e['phen_id']}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(d), str(dst))
    d.mkdir(parents=True, exist_ok=True)
    cand = e["original_image"]["candidate"]
    (d / "candidates").mkdir(exist_ok=True)
    if not (d / "candidates" / cand["local_file"]).exists():
        shutil.copy(ws / e["original_image"]["file"], d / "candidates" / cand["local_file"])
    (d / "candidates.jsonl").write_text(json.dumps(cand, ensure_ascii=False) + "\n", encoding="utf-8")
    return d


def get(obj, path: str):
    for part in path.split("."):
        obj = obj.get(part) if isinstance(obj, dict) else None
    return obj


def check(c: dict, d: Path, outcome: str, detail: str) -> bool:
    k = c["kind"]
    card = read_json(d / F_CARD) if (d / F_CARD).exists() else {}
    if k in ("path-contains", "path-equals"):
        f = d / c["file"]
        v = get(read_json(f), c["path"]) if f.exists() else None
        return v is not None and (norm(c["value"]) in norm(v) if k == "path-contains" else norm(v) == norm(c["value"]))
    if k == "menu-subtype-eligible":
        menu = (card.get("payload") or {}).get("menu") or []
        der = (card.get("derived") or {}).get("menu") or {}
        hits = [der.get(m["id"], {}).get("eligible") for m in menu if m.get("subtype") == c["subtype"]]
        return bool(hits) and all(h is c["eligible"] for h in hits)
    if k == "outcome-in":
        return outcome in c["value"]
    if k == "death-not":
        return outcome != "error" and not (outcome == "dead-original-image" and detail.split(":")[0] in c["value"])
    if k == "no-card-or-route-not":
        if outcome != "card":
            return True
        sc = read_json(d / F_SCENE)
        return (sc.get("reading") or {}).get("x_route", {}).get("source") != c["value"]
    raise ValueError(f"unknown check kind {k}")


def run_entry(ws: Path, e: dict, keep: bool) -> dict:
    phen = e["phenomenon"]
    print(f"\n=== {phen} ({e['phen_id']})", flush=True)
    d = setup(ws, e, keep)
    res = {"phen_id": e["phen_id"], "phenomenon": phen, "steps": {}}

    def need_ok(name, **options):
        code = step(phen, name, **options)
        res["steps"][name] = {"exit": code}
        return code == 0

    outcome, detail = "error", ""
    try:
        if not (keep and (d / F_CARD).exists()) and not need_ok("card"):
            raise RuntimeError("card step failed")
        card = read_json(d / F_CARD)
        if card["verdict"] != "designable":
            outcome, detail = ("dead-card", card.get("death", "")) if card["verdict"] == "not-designable" else ("error", card["verdict"])
            raise StopIteration
        for name in ("expect", "screen"):
            done = (d / F_EXP).exists() if name == "expect" else (d / "ranking.json").exists()
            options = dict(jobs=1, redo=False, original_images=None, k=10, no_prune=False) if name == "screen" else {}
            if not (keep and done) and not need_ok(name, **options):
                raise RuntimeError(f"{name} step failed")
        rank = read_json(d / "ranking.json")[0]
        pid = rank["original_image_id"][:16]
        res["screen_passes"] = passes_screen(rank)
        if not need_ok("read", original_image=pid, redo=False) or not need_ok("design", original_image=pid):
            raise RuntimeError("read or design step failed")
        w = d / D_PRE / pid
        sk = read_json(w / F_DESIGN)
        state, why = "pass", ""
        if sk["verdict"] != "designable":
            state, why = ("dead" if sk["verdict"] == "not-designable" else "error"), f"{sk.get('death')}: {sk.get('reason')}"
        else:
            if not need_ok("change-lists", original_image=pid):
                raise RuntimeError("change-lists step failed")
            rs = read_json(w / F_CHANGE_LISTS)
            if rs["verdict"] != "designable":
                state = "dead" if rs["verdict"] == "not-designable" else "error"
                why = f"{rs.get('death')}: {'; '.join(rs.get('real_check') or []) or rs.get('demoted')}"
        write_json(d / F_PRE, {pid: {"state": state, "detail": why, "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}})
        if state != "pass":
            outcome, detail = ("dead-original-image" if state == "dead" else "error"), why
            raise StopIteration
        if not need_ok("select", pick="1") or not need_ok("assemble-card"):
            raise RuntimeError("select or assemble-card failed")
        outcome = "card"
    except StopIteration:
        pass
    except Exception as exc:
        outcome, detail = "error", str(exc)
    res.update(outcome=outcome, detail=detail)
    res["checks"] = [{**c, "passed": check(c, d, outcome, detail)} for c in e["checks"]]
    for c in res["checks"]:
        print(f"  [{'PASS' if c['passed'] else 'FAIL'}]{'' if c['confirmed'] else ' (expectation)'} {c['what']}", flush=True)
    print(f"  outcome: {outcome} {detail}", flush=True)
    return res


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="cosmos-regression", parents=[config.location_options()])
    ap.add_argument("phen_id", nargs="*", help="run only these entries of the set")
    ap.add_argument("--keep", action="store_true", help="keep the steps already done in each entry's folder")
    a = ap.parse_args(argv)
    config.apply_location_options(a)
    ws, keep, only = config.workspace(), a.keep, a.phen_id
    rset = read_json(ws / "scene-design" / "regression" / "set.json")
    results = [run_entry(ws, e, keep) for e in rset["entries"] if not only or e["phen_id"] in only]
    confirmed = [c for r in results for c in r["checks"] if c["confirmed"]]
    report = {"when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "set_version": rset["version"],
              "prompts": {p.name: load_prompt(p, "User Template locate" if p.name == "prompt02-image-reading.md" else "User Template").version
                          for p in sorted(PROMPTS.glob("*.md")) if p.name != "comparative-terms.md"},
              "confirmed_passed": sum(c["passed"] for c in confirmed), "confirmed_total": len(confirmed), "results": results}
    out = ws / "scene-design" / "regression" / f"report-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.json"
    write_json(out, report)
    print(f"\nconfirmed checks passed: {report['confirmed_passed']}/{report['confirmed_total']} -> {out}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
