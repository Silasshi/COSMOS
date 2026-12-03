"""Image screening: one call per candidate, then a ranking.

The screener scores whether the image shows the phenomenon and whether its feature is visible, and lists
the values of x it can establish; code scores the third criterion from those lists, applies the hard
rejects (text in the picture, false colour) and ranks the pool.
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cosmos import config
from cosmos.io import need, read_json_or_none, retire, write_json
from cosmos.schema import B, I, S, SCHEMAS, arr, enum, obj, register
from cosmos.ask import ask, transport_failed
from cosmos.paths import D_SCREEN, F_EXP

from .common import PROMPTS, Call, load_candidates, CRITERIA, EXIT_UNSCREENED, HOW_SEEN, MAX_UNSURE, PRUNE_AFTER, SCREEN, THRESHOLD_SIDES, UNSURE_TRIES, load_card, norm, step_dir, substring
from .retrieval import score_x, screen_x, sheet_for_prompts

register("screen", obj({
        "criteria": obj({k: obj({"evidence": S} if k == "x_establishable" else {"score": I, "evidence": S}) for k in CRITERIA}),
        "counterfactual_terrain": obj({"holds": B, "reason": S}),
        "has_text": B, "false_colour": B, "false_colour_basis": S, "content": S,
        "x_values_seen": arr(obj({"value": S, "where": S, "route": S, "how": enum(*HOW_SEEN), "side": enum(*THRESHOLD_SIDES),
                                    "basis": S})),
        "context_places": arr(obj({"route": S, "where": S})),
        "total": I, "reason": S,
    }))

# A card that needs one value of x is screened without the counterfactual-terrain question; one that also has
# a context route, without anything about x (the benchmark's question states that value).
register("screen-one-value", obj({k: v for k, v in SCHEMAS["screen"]["properties"].items() if k != "counterfactual_terrain"}))
register("screen-x-stated", obj({**{k: v for k, v in SCHEMAS["screen-one-value"]["properties"].items()
                                    if k not in ("x_values_seen", "context_places")},
                                 "criteria": obj({k: v for k, v in SCHEMAS["screen"]["properties"]["criteria"]["properties"].items()
                                                  if k != "x_establishable"})}))



def check_screening(payload: dict, description: str, xv: dict, terrain: bool) -> list[str]:
    """`xv` is what the screener was told about x (screen_x); `terrain`, whether it was asked the
    counterfactual-terrain question. Criterion 3 carries evidence only: code scores it. When x is
    stated by the benchmark's question (xv["stated"]), nothing about x is asked or checked."""
    errs = []
    crit = payload.get("criteria") or {}
    scores = []
    for k in CRITERIA:
        if k == "x_establishable" and xv["stated"]:
            continue
        c = crit.get(k) or {}
        if not c.get("evidence"):
            errs.append(f"criteria.{k}.evidence is empty")
        if k == "x_establishable":
            continue
        s = c.get("score")
        if s not in (0, 1, 2):
            errs.append(f"criteria.{k}.score must be 0, 1 or 2")
        else:
            scores.append(s)
    ct = payload.get("counterfactual_terrain") or {}
    if terrain and not isinstance(ct.get("holds"), bool):
        errs.append("counterfactual_terrain.holds must be true or false")
    if terrain and not ct.get("reason"):
        errs.append("counterfactual_terrain.reason is empty")
    if not isinstance(payload.get("has_text"), bool):
        errs.append("has_text must be true or false")
    if not isinstance(payload.get("false_colour"), bool):
        errs.append("false_colour must be true or false")
    elif payload["false_colour"]:
        # The source must say it: the picture itself cannot tell true colour from mapped colour.
        basis = (payload.get("false_colour_basis") or "").strip()
        if not basis or basis.lower() not in description.lower():
            errs.append("false_colour_basis must be an exact substring of the source description")
    total = payload.get("total")
    if not isinstance(total, int) or not 1 <= total <= 5:
        errs.append("total must be an integer 1-5")
    elif scores:
        if 0 in scores and total > 2:
            errs.append("total must be at most 2 when is_phenomenon or feature_visible scores 0")
        if 1 in scores and total > 3:
            errs.append("total must be at most 3 when is_phenomenon or feature_visible scores 1")
    if not payload.get("content"):
        errs.append("content is empty")
    if xv["stated"]:
        return errs
    xs = payload.get("x_values_seen")
    if not isinstance(xs, list):
        errs.append("x_values_seen must be a list")
        xs = []
    source = {r["id"]: r["source"] for r in xv["routes"]}
    for i, e in enumerate(xs):
        tag = f"x_values_seen[{i}]"
        if e.get("route") not in source:
            errs.append(f"{tag}.route must be the id of one of the sheet's x_routes {sorted(source)}")
        elif source[e["route"]] == "context" and e.get("how") != "source":
            errs.append(f"{tag}: a context route gives places, listed in context_places; in x_values_seen it takes only "
                        "a value the source description states (how \"source\")")
        if e.get("how") not in HOW_SEEN:
            errs.append(f"{tag}.how must be one of {HOW_SEEN}")
        elif e["how"] == "source" and not substring(e.get("basis", ""), description):
            errs.append(f"{tag}.basis is not an exact substring of the source description")
        if xv["threshold"] and e.get("side") not in ("below", "above"):
            errs.append(f"{tag}.side must be \"below\" or \"above\" the sheet's x_threshold")
        if not xv["threshold"] and e.get("side"):
            errs.append(f"{tag}.side must be empty: the sheet names no threshold")
    places = payload.get("context_places")
    if not isinstance(places, list):
        errs.append("context_places must be a list")
        places = []
    ctx = sorted(r for r, s in source.items() if s == "context")
    for i, e in enumerate(places):
        if e.get("route") not in ctx:
            errs.append(f"context_places[{i}].route must be the id of one of the sheet's context routes {ctx}")
        if not norm(e.get("where")):
            errs.append(f"context_places[{i}].where is empty")
    return errs


def by_query(cands: list[dict]) -> dict[str, list[dict]]:
    """Candidates grouped by the query or category that found them, in fetch order. The page's own
    images (in any language) and original images a person added are left out: they are always screened."""
    groups: dict[str, list[dict]] = {}
    for c in cands:
        if c["origin"].split(":", 1)[0] != "page" and c.get("source") != "local":
            groups.setdefault(c["origin"], []).append(c)
    return groups


def pruned_queries(groups: dict[str, list[dict]], payloads: dict[str, dict]) -> set[str]:
    """Original images that show something else come by query: a query whose first PRUNE_AFTER candidates
    all score 0 on is_phenomenon is screened no further. `payloads` maps original_image_id to its screening
    payload; a missing or failed one never counts as 0."""
    def not_it(c: dict) -> bool:
        crit = (payloads.get(c["original_image_id"]) or {}).get("criteria")
        return isinstance(crit, dict) and (crit.get("is_phenomenon") or {}).get("score") == 0

    return {q for q, cs in groups.items() if len(cs) > PRUNE_AFTER and all(not_it(c) for c in cs[:PRUNE_AFTER])}


def scaled_down(src: Path, long_side: int | None, into: Path) -> Path:
    """`src` when `long_side` is None or its longer side is at most `long_side` pixels, else a copy
    scaled down to that longer side, under the same name in the folder `into`, in the same format."""
    from PIL import Image, ImageOps

    if long_side is None:
        return src
    with Image.open(src) as im:
        fmt, scale = im.format, long_side / max(im.size)
        if scale >= 1:
            return src
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "RGBA", "L"):
            im = im.convert("RGBA" if im.mode in ("P", "LA", "PA") and fmt != "JPEG" else "RGB")
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
        out = into / src.name
        im.save(out, format=fmt, **({} if fmt == "PNG" else {"quality": 92}))
    return out


def named_original_images(cands: list[dict], ids: list[str]) -> set[str]:
    """The full original image ids of the pool that `ids` name (prefixes such as the 16-character file names,
    or full ids; commas also separate). An id that names no candidate, or more than one, stops the
    step before anything is screened."""
    out = set()
    for i in (x.strip().lower() for a in ids for x in a.split(",") if x.strip()):
        hits = [c["original_image_id"] for c in cands if c["original_image_id"].startswith(i)]
        if len(hits) != 1:
            sys.exit(f"--original-images {i}: {len(hits)} candidates of this pool have that id; nothing screened")
        out.add(hits[0])
    return out


SCREEN_PROMPT = PROMPTS / "image-screening.md"


def screen_variant(card: dict) -> tuple[dict, bool, str, str]:
    """What the screener is asked about x and which template and reply schema that takes: (xv, terrain,
    template, schema). A card that needs two or more values is also asked the counterfactual terrain; one
    that needs one value, read from the picture, is not; one that needs one value and has a context route
    is asked nothing about x (the benchmark's question states it)."""
    xv = screen_x(card)
    terrain = xv["required"] >= 2      # one value of x has no two ends to swap: the terrain is not asked
    template, schema = (("User Template", "screen") if terrain else ("User Template x stated", "screen-x-stated") if xv["stated"]
                        else ("User Template one value", "screen-one-value"))
    return xv, terrain, template, schema


def screen_slots(row: dict, sheet: dict, c: dict) -> dict:
    return {
        "phenomenon": row["phenomenon"], "defining_feature": row["defining_feature"], "variable": row["variable"],
        "expectation_sheet": json.dumps(sheet, ensure_ascii=False, indent=1),
        "source_title": c["title"], "source_description": c["description"],
    }


def screen_calls(ws: Path, d: Path, row: dict, args=None) -> list[Call]:
    """The model calls of the screening, filled and not sent: one per candidate named by `args.original images` (ids or
    prefixes), else one per candidate of the pool."""
    xv, _, template, _ = screen_variant(load_card(d)["payload"])
    sheet = sheet_for_prompts(need(d / F_EXP, "expectations"), xv)
    cands = load_candidates(d)
    only = named_original_images(cands, args.original_images) if getattr(args, "original_images", None) else None
    return [Call(f"screen {c['original_image_id'][:16]}", SCREEN_PROMPT, template, screen_slots(row, sheet, c))
            for c in cands if only is None or c["original_image_id"] in only]


def cmd_screen(args) -> None:
    """Screen the pool and rank it. With --original-images, only the original images named are screened (again, under
    the current prompt), their earlier records moving into 02c-screening/attempts/<n>/; every other
    original image keeps its record, and the whole pool is ranked again."""
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    exp = need(d / F_EXP, "expectations")
    xv, terrain, template, schema = screen_variant(load_card(d)["payload"])
    sheet = sheet_for_prompts(exp, xv)
    cands = load_candidates(d)
    only = named_original_images(cands, args.original_images) if getattr(args, "original_images", None) else None
    sdir = d / D_SCREEN
    lock, redone = threading.Lock(), []
    setting = SCREEN                   # channel, model, effort and image size, read once for the whole pool

    def one(c: dict) -> dict:
        """An original image's screening record; one whose call failed outside the model is screened again (and
        so is every one with --redo or named by --original-images), the earlier record moving into
        02c-screening/attempts/<n>/."""
        outp = sdir / f"{c['original_image_id'][:16]}.json"
        if outp.exists():
            old = read_json_or_none(outp)                  # None: half written when a step was killed; screened again
            if old is not None and not args.redo and only is None and not transport_failed(old.get("check_errors") or []):
                return old
            with lock:
                redone.append(retire(sdir, outp.name, into=redone[0] if redone else None))
        print(f"screening {c['file_title']}")
        slots = screen_slots(row, sheet, c)
        with tempfile.TemporaryDirectory(prefix="cosmos-screen-", ignore_cleanup_errors=True) as tmp:
            payload, errors = ask(d, "screen", SCREEN_PROMPT, slots,
                                  [scaled_down(d / "candidates" / c["local_file"], setting["long_side"], Path(tmp))],
                                  lambda p: check_screening(p, c["description"], xv, terrain), reader=setting,
                                  template=template, schema=schema)
        x_count = score_x(payload, xv, terrain) if payload else {}
        rejected = ("text in picture" if payload.get("has_text") is True
                    else "false colour per source" if payload.get("false_colour") is True else "")
        rec = {"candidate": c, "payload": payload, "check_errors": errors, "rejected": rejected, "x_count": x_count}
        write_json(outp, rec)
        return rec

    def run(batch: list[dict]) -> dict[str, dict]:
        # One call per image, independent of every other: run them side by side.
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            return dict(zip([c["original_image_id"] for c in batch], pool.map(one, batch)))

    if only is not None:
        done = run([c for c in cands if c["original_image_id"] in only])
        # Every other original image keeps its record; one that has none keeps what the last ranking said of it.
        before = {r["original_image_id"]: r for r in read_json_or_none(d / "ranking.json") or []}
        for c in (c for c in cands if c["original_image_id"] not in only):
            outp = sdir / f"{c['original_image_id'][:16]}.json"
            done[c["original_image_id"]] = read_json_or_none(outp) or {
                "candidate": c, "payload": {}, "check_errors": [],
                "rejected": (before.get(c["original_image_id"]) or {}).get("rejected") or "not screened"}
    else:
        groups = {} if getattr(args, "no_prune", False) else by_query(cands)   # --no-prune: every candidate is screened
        rest = {c["original_image_id"] for cs in groups.values() for c in cs[PRUNE_AFTER:]}
        done = run([c for c in cands if c["original_image_id"] not in rest])
        pruned = pruned_queries(groups, {pid: r["payload"] for pid, r in done.items()})
        done.update(run([c for q, cs in groups.items() if q not in pruned for c in cs[PRUNE_AFTER:]]))
        for q in pruned:
            for c in groups[q][PRUNE_AFTER:]:
                outp = sdir / f"{c['original_image_id'][:16]}.json"
                done[c["original_image_id"]] = (None if args.redo else read_json_or_none(outp)) or {
                    "candidate": c, "payload": {}, "check_errors": [],
                    "rejected": f"not screened: the first {PRUNE_AFTER} candidates from {q} show something else"}
    results = [done[c["original_image_id"]] for c in cands]

    def key(r):
        # the original images that pass first, fewest unsure marks first; then the total, then the sum of the scores
        p = r["payload"]
        if r.get("rejected"):
            return (False, 0, -1, 0)
        crit = p.get("criteria") if isinstance(p.get("criteria"), dict) else {}
        total = p.get("total") if isinstance(p.get("total"), int) else 0
        ok = passes_screen(p)
        return (ok, -unsure_marks(p) if ok else 0, total, sum((v.get("score") or 0) for v in crit.values() if isinstance(v, dict)))

    results.sort(key=key, reverse=True)
    ranking = [{"rank": i + 1, "original_image_id": r["candidate"]["original_image_id"], "file": r["candidate"]["local_file"],
                "total": r["payload"].get("total"), "criteria": r["payload"].get("criteria"),
                "counterfactual_terrain": r["payload"].get("counterfactual_terrain"),
                "unsure": unsure_marks(r["payload"]) if r["payload"].get("criteria") else None,
                "rejected": r.get("rejected", ""), "check_errors": r["check_errors"]} for i, r in enumerate(results)]
    if (d / "ranking.json").exists() and read_json_or_none(d / "ranking.json") != ranking:
        retire(d, "ranking.json")
    write_json(d / "ranking.json", ranking)
    print(f"screened {len(results)} candidates -> {d / 'ranking.json'}")
    for i, r in enumerate(results[: args.k], 1):
        flag = f" [{r['rejected']}]" if r.get("rejected") else ""
        print(f"  {i}. total={r['payload'].get('total')}{flag} {r['candidate']['file_title']}")
    if not any(passes_screen(r) for r in ranking):
        print("VERDICT: no candidate passes the screen -> no-original-image")
    unscreened = [r for r in results if transport_failed(r["check_errors"]) and (only is None or r["candidate"]["original_image_id"] in only)]
    if unscreened:
        print(f"UNSCREENED: {len(unscreened)} original images, their calls failed outside the model; run screen again")
        sys.exit(EXIT_UNSCREENED)


def unsure_marks(r: dict) -> int:
    """A screening's unsure marks: one for each criterion that scores 1, and one when the
    counterfactual terrain does not hold (a terrain not asked counts as none). Screening the same
    original image twice often flips a single 1, so a mark or two is no reason to turn an original image down; the
    marks order the original images that pass."""
    crit = r.get("criteria") or {}
    return (sum((crit.get(k) or {}).get("score") == 1 for k in CRITERIA)
            + ((r.get("counterfactual_terrain") or {}).get("holds") is False))


def passes_screen(r: dict) -> bool:
    """A screened original image passes when nothing hard-rejects it, every criterion scores 1 or 2 and it
    has at most MAX_UNSURE unsure marks."""
    crit = r.get("criteria") or {}
    return (not r.get("rejected") and all((crit.get(k) or {}).get("score") in (1, 2) for k in CRITERIA)
            and unsure_marks(r) <= MAX_UNSURE)


def screened(d: Path) -> list[dict]:
    """Ranking entries that pass the screen, best first: fewest unsure marks first, then in ranking
    order."""
    return sorted((r for r in need(d / "ranking.json", "ranking") if passes_screen(r)), key=unsure_marks)


def precheck_pool(passing: list[dict], tried) -> list[dict]:
    """Of the original images that pass the screen (in ranking order), those the design pre-check may try,
    given the 16-character ids of the original images it has tried: every full-score original image, and original images with
    an unsure mark up to UNSURE_TRIES of them in all, the ones tried already counted first."""
    left = UNSURE_TRIES - sum(1 for r in passing if unsure_marks(r) and r["original_image_id"][:16] in tried)
    out = []
    for r in passing:
        if unsure_marks(r) and r["original_image_id"][:16] not in tried:
            if left <= 0:
                continue
            left -= 1
        out.append(r)
    return out


def screening_record(d: Path, pid: str) -> dict:
    return need(d / D_SCREEN / f"{pid}.json", f"screening of {pid}")


def original_image_path(d: Path, pid: str) -> Path:
    return d / "candidates" / screening_record(d, pid)["candidate"]["local_file"]
