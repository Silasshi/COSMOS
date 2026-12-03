"""Image retrieval: the expectation sheet and the candidate pool.

The expectation sheet says what images of the phenomenon look like and which queries and Commons
categories to search. The fetch step builds the pool of licensed candidates from Wikimedia Commons (the
phenomenon page's own images first, then categories and searches), Openverse, iNaturalist and NASA;
add-original-image puts a local image with a licensing record into the pool.
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

from cosmos import __version__, config
from cosmos.io import iso, need, retire, write_json, write_whole
from cosmos.schema import S, arr, obj, register
from cosmos.ask import ask, transport_failed
from cosmos.records import run_by
from cosmos.images import MEDIA_TYPES, MIME_EXT, PIL_MIME, diff_hash
from cosmos.forms import PEAK_FORMS, THRESHOLD_FORMS
from cosmos.paths import F_EXP, F_FETCH
from cosmos.canonical import canonical

from . import sources
from .common import PROMPTS, Call, COMMONS_API, CRITERIA, ENWIKI_API, EXIT_UNREACHABLE, MAX_OTHER_WIKIS, MIN_LONG_SIDE, NEAR_DUP_HAMMING, OTHER_WIKIS, POOL_SHARES, REVIEWER_GUIDE_MAX_WORDS, TERRAIN_NOT_ASKED, THUMB_WIDTH, WHOLE_PICTURE_AXIS, X_NOT_ASKED, load_candidates, load_card, nonempty, norm, page_text, page_title, step_dir, substring
from .text_derivation import derive_card

register("expect", obj({
        "phenomenon_summary": obj({"lead_verbatim": S, "plain": S}),
        "feature_appearance": S, "extra_manifestations": arr(S), "confusables": arr(S),
        "queries": arr(S), "categories": arr(S),
        "rater_guide": obj({"what_it_is": S, "law": S, "good_photo_shows": S, "does_not_count": S}),
    }))



def check_expectations(payload: dict, page: str) -> list[str]:
    errs = [e for e in (nonempty(payload, k) for k in (
        "phenomenon_summary.lead_verbatim", "phenomenon_summary.plain", "feature_appearance", "queries", "categories")) if e]
    lead = (payload.get("phenomenon_summary") or {}).get("lead_verbatim", "")
    if lead and not substring(lead, page):
        errs.append("lead_verbatim is not an exact substring of the page text")
    for k in ("extra_manifestations", "confusables"):
        if not isinstance(payload.get(k), list):
            errs.append(f"{k} must be a list")
    if len(payload.get("queries") or []) > 10:
        errs.append("more than 10 queries")
    if len(payload.get("categories") or []) > 5:
        errs.append("more than 5 categories")
    guide = payload.get("rater_guide") or {}
    for k in ("what_it_is", "law", "good_photo_shows", "does_not_count"):
        if not guide.get(k):
            errs.append(f"rater_guide.{k} is empty")
    words = sum(len(str(v).split()) for v in guide.values())
    if words > REVIEWER_GUIDE_MAX_WORDS:
        errs.append(f"rater_guide has {words} words; keep it under {REVIEWER_GUIDE_MAX_WORDS}")
    return errs


def card_x_for_sheet(card: dict) -> tuple[list[dict], dict]:
    """The card's routes to x and values needed, as the screening models see them (no ids). A
    threshold is passed on only when the real form has one (a step, a saturation, a peak or valley):
    for any other form there is nothing the values must fall on both sides of, and screening reads
    the field as a hard requirement."""
    routes = [{"source": r["source"], "how": r["how"], "known_without_y": r["known_without_y"],
               **({"axis": r["axis"]} if r.get("axis") else {})} for r in card["routes"]]
    enough = dict(card["values_needed"])
    if card["law"]["f"]["form"] not in THRESHOLD_FORMS + PEAK_FORMS:
        enough["threshold"] = ""
    return routes, enough


def values_required(card: dict) -> int:
    """How many distinct values of x an original image must hold to pass screening, from the card (its
    payload): one for a binary x; three when every form that may be drawn besides the real one is a
    peak or a valley (two values cannot show a turn); otherwise an ordered pair. The card's own
    values_needed text is not read: it states the same rule in words, and they can drift from it."""
    if card["law"]["x"]["type"] == "binary":
        return 1
    eligible = derive_card(card)["menu"]
    drawable = [m for m in card["menu"] if not m.get("is_real") and eligible[m["id"]]["eligible"]]
    return 3 if drawable and all(m["form"] in PEAK_FORMS for m in drawable) else 2


def screen_x(card: dict) -> dict:
    """What screening is told about x, and what code needs to score criterion 3: the number of values
    required, the card's routes by id, and the threshold the values must straddle (only when the real
    form is a step or a saturation, which has a threshold to cross, and two or more values are needed;
    a real peak or valley is shown by two values on one side of its turn, as enough_values has it, so
    its card's threshold is not passed). A context route is passed as the condition the
    benchmark's question states (statement_kind) and, when two or more values are needed, the axis
    along which it assigns them; its how and known_without_y, written for a viewer who has to find x
    out, are not passed. A context route that gives the whole picture one value is left out when two
    or more values are needed. stated: one value is needed and a context route gives it, since the
    benchmark's question states it; the screener is then not asked about x."""
    required = values_required(card)
    routes, dropped = [], []
    for r in card["routes"]:
        if r["source"] != "context":
            routes.append({"id": r["id"], "source": r["source"], "how": r["how"], "known_without_y": r["known_without_y"]})
        elif required >= 2 and WHOLE_PICTURE_AXIS.search(r.get("axis") or ""):
            dropped.append(r["id"])
        else:
            # one value needs no direction along which values change: the axis is passed only when two or more are needed
            routes.append({"id": r["id"], "source": "context", "benchmark_states": r["statement_kind"],
                           **({"axis": r["axis"]} if required >= 2 else {})})
    crosses = required >= 2 and card["law"]["f"]["form"] in THRESHOLD_FORMS
    stated = required == 1 and any(r["source"] == "context" for r in card["routes"])
    return {"required": required, "routes": routes, "dropped": dropped, "stated": stated,
            "threshold": card_x_for_sheet(card)[1]["threshold"] if crosses else ""}


def score_x(payload: dict, xv: dict, terrain: bool) -> dict:
    """Complete a screening payload from what code decides (the criteria keep their shape).
    Criterion 3 scores 2 when the distinct values of x the screener tied to the sheet's routes and
    the distinct places it listed for the sheet's context routes together reach the number required:
    one value read from the picture and one place make two. When there is a threshold, the values
    lie on both sides of it, each place taking whichever side the values read leave empty, since the
    benchmark's question states its value. Most original images show few values of x directly, so many
    have to come from what the question states, and screening drops only what is clearly short.
    0 when nothing is listed, else 1. When one value is needed and a context route gives it (stated),
    criterion 3 scores 2 and the screener was not asked. A card that needs one value is screened
    without the counterfactual terrain, which is recorded as not asked (holds null, never read as
    "does not hold"). The total is capped as the prompt caps it for the criteria the model scores.
    Returns how criterion 3 was scored."""
    ids = {r["id"] for r in xv["routes"]}
    ctx = {r["id"] for r in xv["routes"] if r["source"] == "context"}
    xs = [e for e in payload.get("x_values_seen") or [] if isinstance(e, dict) and e.get("route") in ids and norm(e.get("value"))]
    n = len({norm(e["value"]) for e in xs})
    places = len({norm(e.get("where")) for e in payload.get("context_places") or []
                  if isinstance(e, dict) and e.get("route") in ctx and norm(e.get("where"))})
    missing = {"below", "above"} - {e.get("side") for e in xs} if xv["threshold"] else set()
    straddles = len(missing) <= places        # each place fills a side the values read leave empty
    if xv["stated"]:
        score = 2
    else:
        score = 2 if n + places >= xv["required"] and straddles else 1 if n or places else 0
    crit = payload.get("criteria") if isinstance(payload.get("criteria"), dict) else {}
    crit["x_establishable"] = {"score": score, "evidence": X_NOT_ASKED if xv["stated"]
                               else (crit.get("x_establishable") or {}).get("evidence", "")}
    payload["criteria"] = {k: crit[k] for k in CRITERIA if k in crit}
    if not terrain:
        payload["counterfactual_terrain"] = {"holds": None, "reason": TERRAIN_NOT_ASKED}
    scores = [(payload["criteria"].get(k) or {}).get("score") for k in CRITERIA]
    cap = 2 if 0 in scores else 3 if 1 in scores or (payload.get("counterfactual_terrain") or {}).get("holds") is False else 5
    total = payload.get("total")
    if isinstance(total, int) and total > cap:
        payload["total"] = cap
    return {"by": "code", "score": score, "values": n, "places": places, "required": xv["required"],
            "threshold": bool(xv["threshold"]), "straddles": straddles, "x_asked": not xv["stated"], "routes": sorted(ids),
            "routes_left_out": xv["dropped"], "terrain_asked": terrain, "total_from_model": total}


EXPECT_PROMPT = PROMPTS / "expectation-sheet.md"


def expect_slots(row: dict, card: dict, page: str) -> tuple[dict, list[dict], dict]:
    """The slots of the expectation sheet, and the card's routes to x and the values needed."""
    routes, enough = card_x_for_sheet(card)
    slots = {
        "phenomenon": row["phenomenon"], "defining_feature": row["defining_feature"],
        "variable": row["variable"], "variable_quote": row["variable_quote"], "page_text": page,
        "x_routes": "\n".join(f"{r['source']} | {r['how']} | {r['known_without_y']}" + (f" | axis: {r['axis']}" if r.get("axis") else "")
                              for r in routes),
        "x_enough": enough["values"] + (f" Threshold: {enough['threshold']}" if enough.get("threshold") else ""),
    }
    return slots, routes, enough


def expect_calls(ws: Path, d: Path, row: dict, args=None) -> list[Call]:
    """The model call of the expectation sheet, filled and not sent."""
    slots, _, _ = expect_slots(row, load_card(d)["payload"], page_text(ws, row["source_url"]))
    return [Call("expect", EXPECT_PROMPT, "User Template", slots)]


def cmd_expect(args) -> None:
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    card = load_card(d)["payload"]
    page = page_text(ws, row["source_url"])
    slots, routes, enough = expect_slots(row, card, page)
    payload, errors = ask(d, "expect", EXPECT_PROMPT, slots, [], lambda p: check_expectations(p, page))
    if transport_failed(errors):
        sys.exit(f"expectations: {errors[0][:300]}; nothing written")
    retire(d, F_EXP)
    write_json(d / F_EXP, {"payload": payload, "check_errors": errors, "verdict": "ok" if not errors else "mechanical-unresolved",
                           "x_routes": routes, "x_enough": enough, "run_by": run_by()})
    print(f"expectations -> {d / F_EXP}  check_errors={len(errors)}")


def sheet_for_prompts(exp: dict, xv: dict) -> dict:
    """The expectation sheet as the screening model sees it: without the queries, the categories,
    the reviewer guide (it states the law) and the page's lead paragraph copied verbatim (a lead often
    defines a phenomenon by its cause), plus the card's routes to x and threshold as screen_x gives
    them. How many values are needed is not passed: code counts the values the screener lists."""
    sheet = {k: v for k, v in exp["payload"].items() if k not in ("queries", "categories", "rater_guide")}
    summary = {k: v for k, v in (sheet.get("phenomenon_summary") or {}).items() if k != "lead_verbatim"}
    return {**sheet, "phenomenon_summary": summary, "x_routes": xv["routes"], "x_threshold": xv["threshold"]}




def strip_html(s: str) -> str:
    return canonical(html.unescape(re.sub(r"<[^>]+>", " ", s or "")))


def license_bucket(short: str) -> str | None:
    s = (short or "").upper()
    if not s:
        return None
    if "NC" in s.split("-") or "-NC" in s or " NC" in s or "ND" in s.split("-") or "-ND" in s or " ND" in s:
        return None
    if s.startswith("CC0") or "CC0" in s:
        return "CC0"
    if s.startswith("PUBLIC DOMAIN") or s == "PD" or s.startswith("PD-") or "PUBLIC DOMAIN" in s:
        return "PD"
    if s.startswith("CC BY-SA") or s.startswith("CC-BY-SA"):
        return "CC-BY-SA"
    if s.startswith("CC BY") or s.startswith("CC-BY"):
        return "CC-BY"
    return None


class Commons:
    def __init__(self):
        self.client = httpx.Client(
            headers={"User-Agent": f"cosmos/{__version__}"},
            timeout=60.0, follow_redirects=True,
        )
        self._last = 0.0
        self.waits: dict[str, dict] = {}            # tries and waits per source (sources.tally), under `label`
        self.label = "commons"

    def _pace(self) -> None:
        wait = self._last + 0.5 - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def _request(self, url: str, params: dict | None = None) -> httpx.Response:
        """One paced GET, tried again over about two minutes after a dropped connection, a timeout, a
        TLS failure, a rate limit or a server error (sources.send_with_backoff)."""
        return sources.send_with_backoff(lambda: self.client.get(url, params=params), self._pace,
                                         self.waits.setdefault(self.label, sources.tally()))

    def _get(self, url: str, params: dict) -> dict:
        resp = self._request(url, {"format": "json", "formatversion": "2", **params})
        try:
            return resp.json()
        except ValueError as exc:
            raise RuntimeError(f"{url} returned non-JSON for {params}: {resp.text[:200]!r}") from exc

    IIPROPS = "url|size|mime|sha1|extmetadata"

    def _imageinfo_pages(self, params: dict) -> list[dict]:
        data = self._get(COMMONS_API, {
            "action": "query", **params, "prop": "imageinfo", "iiprop": self.IIPROPS, "iiurlwidth": str(THUMB_WIDTH),
            "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|ImageDescription|ObjectName|Credit",
        })
        return data.get("query", {}).get("pages", []) or []

    def search(self, query: str, limit: int) -> list[dict]:
        return self._imageinfo_pages({"generator": "search", "gsrsearch": query, "gsrnamespace": "6", "gsrlimit": str(limit)})

    def category(self, cat: str, limit: int) -> list[dict]:
        title = cat if cat.lower().startswith("category:") else f"Category:{cat}"
        return self._imageinfo_pages({"generator": "categorymembers", "gcmtitle": title, "gcmtype": "file", "gcmlimit": str(limit)})

    def page_images(self, wiki_title: str) -> list[dict]:
        data = self._get(ENWIKI_API, {"action": "query", "titles": wiki_title, "prop": "images", "imlimit": "max", "redirects": "1"})
        files = [im["title"] for p in data.get("query", {}).get("pages", []) for im in p.get("images", [])]
        files = [f for f in files if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
        pages = []
        for i in range(0, len(files), 50):
            pages += self._imageinfo_pages({"action": "query", "titles": "|".join(files[i:i + 50])})
        return pages

    def other_language_images(self, wiki_title: str, ask) -> list[tuple[str, dict]]:
        """(language, Commons file page) for the images of the same article in the first
        MAX_OTHER_WIKIS other-language editions of OTHER_WIKIS. A file uploaded to that wiki
        alone (it may be there under fair use) is left out; only files held on Commons count.
        Each request runs through ask(what, fn, lookup), which records a failure and goes on: the
        langlinks lookup on the English edition (a lookup: it counts only when it fails), then one
        per edition (its image list, which of those files Commons holds, and their Commons file
        pages). An edition that fails loses only its own images; a file goes with the first edition
        that brought it."""
        links: dict[str, str] = {}

        def langlinks() -> None:
            data = self._get(ENWIKI_API, {"action": "query", "titles": wiki_title, "prop": "langlinks",
                                          "lllimit": "max", "redirects": "1"})
            links.update({link["lang"]: link["title"] for p in data.get("query", {}).get("pages", []) for link in p.get("langlinks", [])})

        out: list[tuple[str, dict]] = []
        seen: set[str] = set()

        def edition(lang: str) -> None:
            api = f"https://{lang}.wikipedia.org/w/api.php"
            data = self._get(api, {"action": "query", "titles": links[lang], "prop": "images", "imlimit": "max", "redirects": "1"})
            local = [im["title"] for p in data.get("query", {}).get("pages", []) for im in p.get("images", [])]
            local = [t for t in local if t.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
            files: list[str] = []
            for i in range(0, len(local), 50):
                data = self._get(api, {"action": "query", "titles": "|".join(local[i:i + 50]), "prop": "imageinfo", "iiprop": "size"})
                for p in data.get("query", {}).get("pages", []):
                    if p.get("imagerepository") == "shared":
                        f = "File:" + p["title"].split(":", 1)[1]
                        if f not in seen and f not in files:
                            files.append(f)
            pages = []
            for i in range(0, len(files), 50):
                pages += self._imageinfo_pages({"titles": "|".join(files[i:i + 50])})
            seen.update(files)
            out.extend((lang, p) for p in pages)

        ask("langlinks", langlinks, lookup=True)
        for lang in [x for x in OTHER_WIKIS if x in links][:MAX_OTHER_WIKIS]:
            ask(f"{lang} page images", lambda lang=lang: edition(lang))
        return out

    def download(self, url: str) -> bytes:
        return self._request(url).content


def candidate_from_page(page: dict, origin: str) -> dict | None:
    info = (page.get("imageinfo") or [None])[0]
    if not info:
        return None
    mime = info.get("mime", "")
    if mime not in MEDIA_TYPES:
        return None
    if max(info.get("width") or 0, info.get("height") or 0) < MIN_LONG_SIDE:
        return None
    meta = {k: (v or {}).get("value", "") for k, v in (info.get("extmetadata") or {}).items()}
    bucket = license_bucket(meta.get("LicenseShortName", ""))
    if bucket is None:
        return None
    return {
        "file_title": page.get("title", ""), "source": "commons", "origin": origin,
        "source_url": info.get("descriptionurl", ""), "file_url": info.get("url", ""),
        "thumb_url": info.get("thumburl") or info.get("url", ""), "mime": mime,
        "width": info.get("width"), "height": info.get("height"), "sha1": info.get("sha1", ""),
        "license": bucket, "license_short": meta.get("LicenseShortName", ""), "license_evidence_url": meta.get("LicenseUrl", "") or info.get("descriptionurl", ""),
        "author": strip_html(meta.get("Artist", "")), "title": strip_html(meta.get("ObjectName", "")) or page.get("title", ""),
        "description": strip_html(meta.get("ImageDescription", "")), "credit": strip_html(meta.get("Credit", "")),
    }


def pool_caps(limit: int) -> dict[str, int]:
    """Room per source in a pool of `limit`, in priority order. Commons comes
    first and has the largest share, but every other source has room of its
    own, so a well-stocked Commons cannot fill the whole pool."""
    share = {k: int(limit * s) for k, s in POOL_SHARES.items()}
    return {"page": share["page"], "commons": limit - sum(share.values()),
            "openverse": share["openverse"], "inaturalist": share["inaturalist"], "nasa": share["nasa"]}


def pool_bucket(c: dict) -> str:
    return "page" if c["origin"].split(":", 1)[0] == "page" else c["source"]


def near_twin(h: int, kept: list[dict]) -> dict | None:
    return next((k for k in kept if k.get("dhash") is not None and bin(h ^ k["dhash"]).count("1") <= NEAR_DUP_HAMMING), None)


def admit(c: dict, blob: bytes, cdir: Path, kept: list[dict], near_dups: bool = True) -> str:
    """Store one image in the pool as a working copy no wider than a Commons
    thumbnail, whatever its source. Returns '' when stored, else why not: an
    unreadable or unsupported file, a long side below MIN_LONG_SIDE, or the
    same picture as a kept candidate (identical bytes, or, unless near_dups is
    False, difference hashes within NEAR_DUP_HAMMING bits)."""
    from PIL import Image, ImageOps

    try:
        im = Image.open(io.BytesIO(blob))
        im.load()
        fmt = im.format or ""
        mime = PIL_MIME.get(fmt)
        if mime is None:
            return f"unsupported image type {fmt or 'unknown'}"
        size = im.size
        if max(size) < MIN_LONG_SIDE:
            return f"long side {max(size)} px is below {MIN_LONG_SIDE}"
        if im.width > THUMB_WIDTH:
            im = ImageOps.exif_transpose(im)
            if im.mode not in ("RGB", "RGBA", "L"):
                im = im.convert("RGBA" if im.mode in ("P", "LA", "PA") else "RGB")
            if fmt == "JPEG" and im.mode == "RGBA":
                im = im.convert("RGB")
            if im.width > THUMB_WIDTH:
                im = im.resize((THUMB_WIDTH, max(1, round(im.height * THUMB_WIDTH / im.width))), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format=fmt, **({} if fmt == "PNG" else {"quality": 92}))
            blob = buf.getvalue()
    except Exception as exc:
        return f"unreadable image ({exc})"
    pid = hashlib.sha256(blob).hexdigest()
    twin = next((k for k in kept if k.get("original_image_id") == pid), None)
    if twin:
        return f"same file as {twin['file_title']}"
    dh = diff_hash(blob)
    twin = near_twin(dh, kept) if near_dups else None
    if twin:
        return f"near-duplicate of {twin['file_title']}"
    path = cdir / f"{pid[:16]}{MIME_EXT[mime]}"
    path.write_bytes(blob)
    if not c.get("width") or not c.get("height"):
        c["width"], c["height"] = size
    c.update({"mime": mime, "original_image_id": pid, "local_file": path.name, "dhash": dh})
    kept.append(c)
    return ""


def cmd_fetch(args) -> None:
    """Build the candidate pool: Commons (the phenomenon page's own images,
    the English article's first, then those of the same article in other
    languages; categories and searches, taken in turn), then Openverse, iNaturalist and NASA, each
    up to its room in pool_caps. Room a source leaves unused goes to the
    others, Commons first; the page's own images never get more than their share. Original images
    added with add-original-image stay in the pool and do not count against --limit. With --more, every
    candidate already in the pool stays and up to --limit new ones are added.

    02b-fetch.json records every source's requests and failures and every download that failed, each
    failure with its cause class (sources.failure_cause: network, source or rate-limit). A source that
    could not be reached at all (every request failed, or every download from it) leaves a pool the
    sourcing rules did not intend, and so does one whose requests or downloads failed by the network
    at least half the time: a failing network must not thin a pool and so decide the phenomenon. The
    step then exits with EXIT_UNREACHABLE after writing its records (unreachable, each with its cause:
    network when the network rule holds, else the commonest cause), so a driver keeps the
    phenomenon from screening and fetches again later. A source that failed in part for its own reasons
    is only recorded."""
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    exp_rec = need(d / F_EXP, "expectations")
    if exp_rec.get("verdict", "ok") != "ok":
        sys.exit(f"expectation sheet says {exp_rec['verdict']}; nothing to fetch")
    exp = exp_rec["payload"]
    queries = exp.get("queries") or []
    caps = pool_caps(args.limit)
    commons, other = Commons(), sources.Client()
    found: dict[str, list[dict]] = {b: [] for b in caps}
    old = load_candidates(d) if (d / "candidates.jsonl").exists() else []
    kept = old if args.more else [c for c in old if c.get("source") == "local"]
    seen: set[str] = {c.get("sha1") or c.get("thumb_url") for c in kept}

    def take(cands: list[dict | None], bucket: str) -> None:
        for c in cands:
            key = c and (c["sha1"] or c["thumb_url"])
            if key and key not in seen:
                seen.add(key)
                found[bucket].append(c)

    asked: dict[str, int] = {}
    failed: dict[str, list[dict]] = {}

    def ask_source(source: str, what: str, fn, lookup: bool = False) -> None:
        """One request (or one search) of a source. A failing one is recorded with its cause and skipped;
        the others still run. A lookup only finds what the source then asks for (the page's langlinks,
        the Openverse token), so it counts as a request only when it fails: a source is unreachable when
        it gave nothing because every request it made failed."""
        asked[source] = asked.get(source, 0) + (0 if lookup else 1)
        commons.label = source
        try:
            fn()
        except (httpx.HTTPError, RuntimeError) as exc:
            asked[source] += 1 if lookup else 0
            failed.setdefault(source, []).append({"cause": sources.failure_cause(exc), "error": f"{what}: {exc}"[:500]})
            print(f"  {what}: {exc}")

    title = page_title(row["source_url"])
    ask_source("page", "page images", lambda: take([candidate_from_page(p, "page") for p in commons.page_images(title)], "page"))
    take([candidate_from_page(p, f"page:{lang}") for lang, p in commons.other_language_images(
        title, lambda what, fn, lookup=False: ask_source("page-langs", what, fn, lookup))], "page")
    # Every category and every search is asked, and their candidates are taken in turn, one from each
    # per round (categories first within a round): a broad category must not fill the Commons room
    # before the specific searches get in.
    turns: list[list[dict]] = []
    for cat in exp.get("categories") or []:
        ask_source("commons", f"category {cat!r}", lambda cat=cat: turns.append(
            [c for c in (candidate_from_page(p, f"category:{cat}") for p in commons.category(cat, 30)) if c]))
    for q in queries:
        ask_source("commons", f"search {q!r}", lambda q=q: turns.append(
            [c for c in (candidate_from_page(p, f"search:{q}") for p in commons.search(q, 20)) if c]))
    take([t[i] for i in range(max(map(len, turns), default=0)) for t in turns if i < len(t)], "commons")
    # iNaturalist holds observations of organisms, so it is searched only for biology; NASA's
    # library answers bare names better than the descriptive queries written for Commons.
    per_source = {"openverse": queries, "inaturalist": queries if row.get("discipline") == "biology" else [],
                  "nasa": [row["phenomenon"], *queries]}
    for name, search in (("openverse", sources.openverse), ("inaturalist", sources.inaturalist), ("nasa", sources.nasa)):
        if caps[name] > 0 and per_source[name]:     # what fails outside its searches is the source's lookup
            ask_source(name, name, lambda name=name, search=search: take(
                search(other, per_source[name], 3 * caps[name], min_side=MIN_LONG_SIDE), name), lookup=True)
    for name, n in other.asked.items():             # the searches inside a source, each query on its own
        asked[name] = asked.get(name, 0) + n
        failed.setdefault(name, []).extend(other.failed.get(name, []))

    cdir = d / "candidates"
    cdir.mkdir(exist_ok=True)
    target = len(kept) + args.limit
    downloads: dict[str, dict] = {}

    def fill(bucket: str, room: int) -> None:
        got = 0
        while got < room and len(kept) < target and found[bucket]:
            c = found[bucket].pop(0)
            tally = downloads.setdefault(bucket, {"tried": 0, "failed": 0, "causes": {}})
            tally["tried"] += 1
            commons.label = f"{bucket} downloads"
            try:
                blob = commons.download(c["thumb_url"]) if c["source"] == "commons" else other.download(c["thumb_url"], c["source"])
            except (httpx.HTTPError, RuntimeError) as exc:
                tally["failed"] += 1
                cause = sources.failure_cause(exc)
                tally["causes"][cause] = tally["causes"].get(cause, 0) + 1
                print(f"  download failed {c['file_title']}: {exc}")
                continue
            why = admit(c, blob, cdir, kept)
            if why:
                print(f"  skipped {c['file_title']}: {why}")
            else:
                got += 1

    for bucket, room in caps.items():
        fill(bucket, room)
    for bucket in ("commons", "openverse", "inaturalist", "nasa"):
        fill(bucket, target)
    def cut_off(n: int, causes: dict[str, int]) -> str:
        """Why a source of n requests (or n downloads) counts as unreachable, or "": the network when at
        least half of them failed by it, else the commonest cause when every one failed."""
        if n and 2 * causes.get("network", 0) >= n:
            return "network"
        return max(causes, key=causes.get) if n and sum(causes.values()) >= n else ""

    why = {s: cut_off(n, Counter(f["cause"] for f in failed.get(s, []))) for s, n in asked.items()} | {
        f"{b} downloads": cut_off(t["tried"], t["causes"]) for b, t in downloads.items()}
    unreachable = sorted(s for s, w in why.items() if w)
    by_source, by_license = {}, {}
    for c in kept:
        by_source[pool_bucket(c)] = by_source.get(pool_bucket(c), 0) + 1
        by_license[c["license"]] = by_license.get(c["license"], 0) + 1
    waits = {k: v for k, v in {**commons.waits, **other.waits}.items() if v["tries"]}
    retire(d, "candidates.jsonl", F_FETCH, *(() if args.more else ("ranking.json",)))
    rec = {"limit": args.limit, "more": args.more, "time": iso(time.time()), "run_by": run_by(),
           "requests": {s: {"asked": n, "failed": failed.get(s, [])} for s, n in asked.items()},
           "downloads": downloads, "kept": by_source, "unreachable": unreachable,
           "unreachable_causes": {s: why[s] for s in unreachable}, "waits": waits}
    write_json(d / F_FETCH, rec)
    write_whole(d / "candidates.jsonl", "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in kept))
    print(f"fetched {len(kept)} licensed candidates -> {d / 'candidates.jsonl'}  room {caps}\n"
          f"  by source {by_source}  by licence {by_license}")
    print("  waits: " + "; ".join(f"{k} {v['tries']} tries {v['seconds']:.0f} s, {v['retries']} again after {v['waited']:.0f} s "
                                  f"(429 x{v['429']}, Retry-After max {v['retry_after_max']:.0f} s, transport {v['transport_retried']})"
                                  for k, v in waits.items()))
    if unreachable:
        print(f"UNREACHABLE: {unreachable_detail(rec)}")
        sys.exit(EXIT_UNREACHABLE)


def unreachable_detail(fetch: dict) -> str:
    """The sources a fetch record (02b-fetch.json) could not reach, each with its cause (a source
    with no recorded cause is named alone)."""
    why = fetch.get("unreachable_causes") or {}
    return ", ".join(f"{s} ({why[s]})" if s in why else s for s in fetch.get("unreachable") or [])


def cmd_add_original_image(args) -> None:
    """Put a local original image into a phenomenon's candidate pool, to be screened
    and ranked like a fetched one. Its licensing record
    must name a licence on the whitelist, and the original image passes the same size
    check as a fetched one. A person chose this original image, so only an exact
    duplicate is refused; a near-duplicate by average hash is reported and
    added anyway. Without a source file URL in the record, file_url points at
    the working copy, relative to the phenomenon's folder."""
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    original_image, record = Path(args.original_image), Path(args.record)
    try:
        asset = sources.licensing_record(record)
        c = sources.local_candidate(asset, original_image.name, record.name)
        blob = original_image.read_bytes()
    except (OSError, ValueError, sources.SourceError) as exc:
        sys.exit(f"refused: {exc}")
    c["sha1"] = hashlib.sha1(blob).hexdigest()
    cdir = d / "candidates"
    cdir.mkdir(exist_ok=True)
    pool = load_candidates(d) if (d / "candidates.jsonl").exists() else []
    twin = next((k for k in pool if k.get("sha1") == c["sha1"]), None)
    if twin:
        sys.exit(f"refused: already in the pool as {twin['file_title']}")
    # A candidate without a stored difference hash takes it from its stored copy.
    pool = [k if k.get("dhash") is not None or not (cdir / k["local_file"]).exists()
            else {**k, "dhash": diff_hash((cdir / k["local_file"]).read_bytes())} for k in pool]
    why = admit(c, blob, cdir, pool, near_dups=False)
    if why:
        sys.exit(f"refused: {why}")
    twin = near_twin(c["dhash"], pool[:-1])
    c["thumb_url"] = f"candidates/{c['local_file']}"
    c["file_url"] = c["file_url"] or c["thumb_url"]
    with (d / "candidates.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    status = (asset.get("verification") or {}).get("status") or "not stated"
    print(f"added {original_image.name} as {c['local_file']} ({c['license']}, {c['license_short']}, {c['width']}x{c['height']}) -> {d / 'candidates.jsonl'}")
    if twin:
        print(f"  note: near-duplicate by average hash of {twin['file_title']}; added anyway")
    if status != "verified":
        print(f"  WARNING: the licensing record's verification status is {status!r}; check the licence on {c['source_url']}")
