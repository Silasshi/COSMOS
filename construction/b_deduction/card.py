"""Assembly of the scene card of one original image from the phenomenon card, the design and the change lists.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from cosmos import config
from cosmos.io import need, write_json
from cosmos.usage import usage_summary
from cosmos.paths import F_CHANGE_LISTS, F_SCENE, F_DESIGN

from .common import load_card, slugify, step_dir
from .image_reading import load_facts
from .text_derivation import card_for_design


def build_card(d: Path, row: dict, crec: dict, original_image: dict, pid: str, skr: dict, rsr: dict) -> dict:
    """The scene card of the design of one original image."""
    cardv = card_for_design(crec)
    menu = {m["id"]: m for m in cardv["menu"]}
    fx = load_facts(d, pid)
    sk, rs = skr["payload"], rsr["payload"]
    traces = {c["id"]: c for c in rs.get("counterfactuals") or []}
    demoted = rsr.get("demoted") or {}
    candidates = []
    for seat, c in enumerate(sk["candidates"], 1):
        m = menu[c["menu_id"]]
        why = demoted.get(c["id"], "")
        if why.startswith("dropped"):
            continue
        role = "distractor" if why else c["role"]
        t = traces.get(c["id"]) if role == "gold" and not m.get("is_real") else None
        candidates.append({"id": c["id"], "menu_id": c["menu_id"], "seat": seat, "subtype": m["subtype"], "form": m["form"],
                           "x_star": m.get("x_star", ""), "is_real": bool(m.get("is_real")), "role": role, "reason": c.get("reason", ""),
                           "constant": c.get("constant", ""), "pivot": c.get("pivot", ""), "refs": c.get("refs") or [],
                           "x_star_values": c.get("x_star_values") or [], "blocked_by": c.get("blocked_by") or [],
                           "demoted_at_change_lists": why, "status": "candidate",
                           "changes": (t or {}).get("changes", [])})
    law = crec["payload"]["law"]
    removed = set(rsr.get("context_removed") or [])
    context = [c for c in sk.get("context") or [] if c.get("id") not in removed]
    cf_gold = [c for c in candidates if not c["is_real"] and c["role"] == "gold"]
    route = next(r for r in cardv["routes"] if r["id"] == sk["x"]["route"])
    attributes = {
        "law_form": law["f"]["form"], "x_type": law["x"]["type"], "x_source": route["source"],
        # the chain starts with the law under test; its length is the number of laws after it
        "chain_length": max(0, len(law.get("chain") or []) - 1), "modification_subtype": sorted({c["subtype"] for c in cf_gold}),
        "gold_world_count": len(cf_gold), "edit_region_count": len(sk["editing"].get("edit_regions") or []), "scene_type": "",
    }
    card = {
        "phenomenon_name_id": slugify(row["phenomenon"]) + "-" + pid[:8],
        "pair": row, "original_image": {**original_image, "reading": {**original_image.get("reading", {}), "facts": fx["facts"], "sentences": fx["sentences"],
                                                    "grid": fx["grid"]}},
        "phenomenon": crec["payload"] | {"derived": crec["derived"]},
        "modification": sk["modification"], "candidates": candidates,
        "context": context, "context_removed_at_change_lists": sorted(removed),
        "reading": {"x_route": route, "x_values": sk["x"]["values"], "threshold_basis": sk["x"].get("threshold_basis"),
                    "x_scene_fact": sk["x"].get("scene_fact"), "x_high_side": sk["x"].get("high_side", ""),
                    "x_peak_side": sk["x"].get("peak_side") or {}},
        "editing": sk["editing"],
        "traces": {"real_check": rsr.get("real_check") or [], "set_aside": rsr.get("set_aside") or [],
                   "candidate_decisions": demoted, "counterfactuals": rs.get("counterfactuals") or []},
        "attributes": attributes,
        "validation": {"check_errors": {"phenomenon": crec.get("check_errors") or [], "design": skr.get("check_errors") or [],
                                       "change_lists": rsr.get("check_errors") or []},
                       "calls": (calls := usage_summary(d / "calls", original_image=pid)),
                       "cost_usd": round(sum(s["cost_usd"] for s in calls.values()), 4)},
        "card_version": "two-layer",
    }
    return card


def cmd_assemble_card(args) -> None:
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    crec = load_card(d)
    original_image = need(d / "original-image.json", "original-image.json")
    pid = original_image["human_decision"]["original_image"]
    skr, rsr = need(d / F_DESIGN, "design"), need(d / F_CHANGE_LISTS, "change lists")
    if skr.get("verdict") != "designable" or rsr.get("verdict") != "designable":
        sys.exit("the chosen original image's design is not designable; no card")
    card = build_card(d, row, crec, original_image, pid, skr, rsr)
    write_json(d / F_SCENE, card)
    print(f"card -> {d / F_SCENE}  attributes={json.dumps(card['attributes'], ensure_ascii=False)}")
