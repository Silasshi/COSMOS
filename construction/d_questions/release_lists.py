"""The release lists the evaluation reads: one row per phenomenon that goes into the dataset in this batch.

A phenomenon goes in when its questions are assembled from the review record as it is now (a redraw put in
place changes the record, and the questions are built again) and the image check calls every image it uses
drawn: the checker's record of the image as it is now, made beside the original image and told what the
version should show, says "drawn" (<evaluation>/validity/image-check/<phen_id>/<candidate>-opus.json), or the
author, having looked at an image the check did not call drawn, accepts it over the check
(<candidate>-author.json beside it). The blind reading takes no part. A phenomenon set aside (a "deferred"
event in its events.jsonl, or given up since) stays out until a later "deferred phenomenon rescued" event. A
phenomenon an earlier list named is not listed again. Each row names the phenomenon's package by the hash of
the whole 07-phenomenon.json, so an evaluation record can say which version of each phenomenon it ran; verdict is
"ok" and decided is when the last of its images was checked.

Writes <workspace>/question-design/release/batch-<n>.json: batch, generated, sha256 (over the phenomena list,
serialized with sorted keys, no spaces and UTF-8 as is), phenomena. An existing list is never overwritten.

A released phenomenon may change later (an image redrawn, its questions built again); the lists then come out
again as a new version, never in place: version <v> writes release/v<v>/batch-<n>.json for every list of
version v - 1 (the first version is the lists above), the same phenomena in the same order, each row with its
package's hash as it is now. A row whose package is unchanged is kept as it was; a phenomenon rebuilt on
another original image (its phenomenon id, which names the image, changed) gets its row as a new list makes it;
for every phenomenon whose package changed, one line per change goes to release/changes.jsonl: the image that
changed (candidate, real or counterfactual, hash before and after) and the texts that changed, the package's
hash before and after, why, who decided, when. A changed phenomenon must be assembled from its review record
as it is now, and its earlier package must still be kept (07-phenomenon.json under attempts/), or nothing is
written.

A version may also add one new list (add_batch): the phenomena no earlier list names that would go in a batch,
each with a "phenomenon added" line in changes.jsonl.

A version is read from the lists of version v - 1, or from an earlier version named as its base: a version may
be only a reading of an earlier one's lists (withdrawn.json takes phenomena out of it "from_release" on) and so
have no lists of its own; the next written version then starts from the lists that reading reads.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from cosmos import config
from cosmos.io import read_json, sha256_file, write_json
from cosmos.paths import F_PHENOMENON, Workspace

from . import common as c

CHECKER, PASSED = "opus", ("drawn",)    # the image check's checker whose verdict decides, and the verdict that passes
DEFERRED, RESCUED = ("deferred", "deferred phenomenon given up for now"), "deferred phenomenon rescued"


def out_dir(ws: Path) -> Path:
    return Workspace(ws).release_dir


def checks_dir() -> Path:
    """Where the image check's records are: <evaluation>/validity/image-check."""
    return config.evaluation_root() / "validity" / "image-check"


def live_images(ws: Path, phen: str) -> list[dict]:
    """Every image the image review accepted, as its record names it."""
    from construction.c_generation.judge import live_images as live

    return live(ws, phen)


def check_done(checks: Path, img: dict, checker: str) -> dict | None:
    """The checker's record of the image, when it is of this image."""
    from construction.c_generation.image_check import done

    return done(checks, img, checker)


def author_accepted(checks: Path, img: dict) -> dict | None:
    """The author's acceptance of the image over the check, when it is of this image."""
    from construction.c_generation.image_check import author_accepted as accepted

    return accepted(checks, img)


def iso(stamp: str) -> str:
    """20261016T230505Z -> 2026-10-16T23:05:05Z"""
    return datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%dT%H:%M:%SZ")


def listed(ws: Path) -> set[str]:
    return {r["phen_id"] for f in out_dir(ws).glob("batch-*.json") for r in read_json(f)["phenomena"]}


def deferred(ws: Path, phen: str) -> bool:
    """Whether the phenomenon's latest word on a deferral (its events.jsonl) keeps it out of the lists: set
    aside ("deferred", or given up since) and not rescued after."""
    f = Workspace(ws).events(phen)
    last = None
    for line in (f.read_text(encoding="utf-8").splitlines() if f.exists() else []):
        ev = json.loads(line).get("event") if line.strip() else None
        last = "out" if ev in DEFERRED else "in" if ev == RESCUED else last
    return last == "out"


def package_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows_hash(rows: list[dict]) -> str:
    body = json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def row(ws: Path, phen: str) -> dict | None:
    """The phenomenon's row, or None when it is not assembled from its review record as it is now, or the image
    check of an image it uses, as the image is now, is not on record or did not call it drawn."""
    f = c.run_dir(ws, phen) / F_PHENOMENON
    phenomenon = read_json(f)
    if phenomenon["state"] != "assembled" or deferred(ws, phen):
        return None
    if phenomenon["review"]["sha256"] != sha256_file(c.image_runs_dir(ws) / phen / "03-review.json"):
        return None                                       # built from an earlier review record
    times, checks = [], checks_dir()
    for img in live_images(ws, phen):
        rec = check_done(checks, {**img, "phen_id": phen}, CHECKER)
        if rec is None:
            return None
        if rec["verdict"] not in PASSED:
            author = author_accepted(checks, {**img, "phen_id": phen})    # the author's look over the check's
            if author is None:
                return None
            times.append(author["at"])
        else:
            times.append(rec["checked"])
    return {"phen_id": phen, "phenomenon_name_id": phenomenon["phenomenon_name_id"], "package_sha256": package_hash(f), "verdict": "ok", "decided": iso(max(times))}


def build(ws: Path, n: int) -> dict:
    out = out_dir(ws) / f"batch-{n}.json"
    if out.exists():
        raise SystemExit(f"{out} exists already; a list is never overwritten")
    done = listed(ws)
    phenomena = [r for r in (row(ws, f.parent.name) for f in sorted(c.runs_dir(ws).glob(f"*/{F_PHENOMENON}"))
                        if f.parent.name not in done) if r]
    rec = {"batch": n, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "sha256": rows_hash(phenomena), "phenomena": phenomena}
    write_json(out, rec)
    print(f"batch {n}: {len(phenomena)} phenomena -> {out}", flush=True)
    return rec


def version_dir(ws: Path, v: int) -> Path:
    """Version v of the lists: the first is the release folder itself, a later one release/v<v>/."""
    return out_dir(ws) if v == 1 else out_dir(ws) / f"v{v}"


def kept_package(ws: Path, phen: str, sha: str) -> dict:
    """The phenomenon's package of this hash: the one in place, or an earlier one kept under attempts/."""
    d = c.run_dir(ws, phen)
    for f in [d / F_PHENOMENON] + sorted(d.glob(f"attempts/*/{F_PHENOMENON}")):
        if package_hash(f) == sha:
            return read_json(f)
    raise SystemExit(f"{phen}: no package of hash {sha[:12]} is kept; what changed cannot be recorded")


def changes(before: dict, after: dict) -> tuple[list[dict], list[str]]:
    """What differs between two packages of one phenomenon: each image (candidate, real or counterfactual,
    hash before and after) and the texts (the context block and each question's text)."""
    def images(pkg: dict) -> dict[str, str]:
        return {it["candidate_id"]: it["image"]["sha256"] for it in pkg["items"]}
    a, b = images(before), images(after)
    real = {k for k, g in after["gold"].items() if g.get("live") and g["anomaly"] == after["letters"]["anomaly"]["consistent"]}
    imgs = [{"candidate_id": k, "image": "real" if k in real else "counterfactual", "image_sha256_before": a.get(k, ""),
             "image_sha256_after": b.get(k, "")} for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
    return imgs, [q for q in ("context",) + c.QUESTIONS if before["text"][q] != after["text"][q]]


def version(ws: Path, v: int, by: str, why: str, add_batch: bool = False, base: int | None = None) -> list[dict]:
    """Version v of the lists, and the lines of changes.jsonl for it; returns the lines. The lists are read from
    version base (v - 1 when not given). With add_batch, the version also holds one new list, batch-<n+1>.json:
    the phenomena no list of the version read names that would go in a batch (row: assembled from the review
    record as it is now, every image drawn by the image check or accepted by the author over it), each with a
    line "phenomenon added"."""
    base = v - 1 if base is None else base
    old, new = version_dir(ws, base), version_dir(ws, v)
    lists = sorted(old.glob("batch-*.json"), key=lambda f: int(f.stem.split("-")[1])) if 1 <= base < v else []
    if not lists or new.exists():
        raise SystemExit(f"version {v}: needs the lists of version {base} and no {new} yet; a list is never overwritten")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out, lines = [], []
    for f in lists:
        man, rows = read_json(f), []
        for r in man["phenomena"]:
            phen, pf = r["phen_id"], c.run_dir(ws, r["phen_id"]) / F_PHENOMENON
            sha = package_hash(pf)
            if sha == r["package_sha256"]:
                rows.append(r)
                continue
            pkg, rf = read_json(pf), c.image_runs_dir(ws) / phen / "03-review.json"
            if pkg["state"] != "assembled" or pkg["review"]["sha256"] != sha256_file(rf):
                raise SystemExit(f"{phen}: its package is {pkg['state']}, or built from an earlier review record; "
                                 "build its questions again first")
            imgs, texts = changes(kept_package(ws, phen, r["package_sha256"]), pkg)
            if pkg["phenomenon_name_id"] != r["phenomenon_name_id"]:   # another original image (the phenomenon id names it): the row as a new release makes it
                fresh = row(ws, phen)
                if fresh is None:
                    raise SystemExit(f"{phen}: on its new original image, an image it uses is not checked drawn")
                rows.append(fresh)
            else:
                redrawn = [x["redrawn"]["at"] for x in read_json(rf)["variants"]
                           if x.get("redrawn") and x["candidate_id"] in {i["candidate_id"] for i in imgs}]
                rows.append({**r, "package_sha256": sha, "decided": max([r["decided"]] + [iso(t) for t in redrawn])})
            moved = [f"the original image changed: phenomenon {r['phenomenon_name_id']} is now {pkg['phenomenon_name_id']}"] if pkg["phenomenon_name_id"] != r["phenomenon_name_id"] else []
            for i in imgs or [{"candidate_id": "", "image": "", "image_sha256_before": "", "image_sha256_after": ""}]:
                what = moved + ([f"the {i['image']} image of {i['candidate_id']} redrawn"] if i["candidate_id"] else []) + (
                    [f"texts changed: {', '.join(texts)}"] if texts else [])
                lines.append({"time": now, "phen_id": phen, "phenomenon_name_id": pkg["phenomenon_name_id"], "manifest": f"{new.name}/{f.name}",
                              "what": "; ".join(what), **i, "texts_changed": texts, "package_sha256_before": r["package_sha256"],
                              "package_sha256_after": sha, "why": why, "decided_by": by})
        out.append((new / f.name, {"batch": man["batch"], "generated": now, "sha256": rows_hash(rows), "phenomena": rows}))
    if add_batch:
        n = max(int(f.stem.split("-")[1]) for f in lists) + 1
        named = {r["phen_id"] for f in lists for r in read_json(f)["phenomena"]}
        phenomena = [r for r in (row(ws, f.parent.name) for f in sorted(c.runs_dir(ws).glob(f"*/{F_PHENOMENON}"))
                            if f.parent.name not in named) if r]
        if not phenomena:
            raise SystemExit(f"version {v}: no phenomenon to add")
        out.append((new / f"batch-{n}.json", {"batch": n, "generated": now, "sha256": rows_hash(phenomena), "phenomena": phenomena}))
        lines += [{"time": now, "phen_id": r["phen_id"], "phenomenon_name_id": r["phenomenon_name_id"], "manifest": f"{new.name}/batch-{n}.json",
                   "what": "phenomenon added", "candidate_id": "", "image": "", "image_sha256_before": "", "image_sha256_after": "",
                   "texts_changed": [], "package_sha256_before": "", "package_sha256_after": r["package_sha256"], "why": why,
                   "decided_by": by} for r in phenomena]
    for path, rec in out:
        write_json(path, rec)
        print(f"{path}: {len(rec['phenomena'])} phenomena", flush=True)
    with (out_dir(ws) / "changes.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        for ln in lines:
            fh.write(json.dumps(ln, ensure_ascii=False) + "\n")
    print(f"version {v}: {len({ln['phen_id'] for ln in lines})} phenomena changed, {len(lines)} lines in changes.jsonl", flush=True)
    return lines
