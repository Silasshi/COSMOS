"""Image sources beside Wikimedia Commons for the candidate pool, and the
licensing record that lets a local image join the pool by hand.

Each search source is one function that takes the search queries of a
phenomenon's expectation sheet and a cap, and returns candidate dicts with
exactly the keys of a Commons candidate (see `retrieval`). Downloading,
resolution and duplicate checks happen in the fetch step, the same for every
source.

Licensing is a whitelist: public domain, CC0, CC BY and CC BY-SA, read from
the source's own structured licence field (Openverse ``license``, iNaturalist
per-original-image ``license_code``, the SPDX identifier of a licensing record). NC and
ND never pass, and a licence the mapping cannot read is a rejection. NASA
states no per-item licence; its items count as public domain under the NASA
media usage guidelines only when nothing in the item names another rights
holder.
"""

from __future__ import annotations

import html
import json
import os
import re
import time
from pathlib import Path

import httpx

from cosmos import __version__, config

OPENVERSE_API = "https://api.openverse.org/v1/images/"
OPENVERSE_TOKEN_API = "https://api.openverse.org/v1/auth_tokens/token/"
# One Openverse token is shared by every process on the machine until shortly before it expires: the token
# endpoint throttles hard (a 429 with a Retry-After of hours), and a token per fetch reached that within a day.
# The file sits outside every repository and workspace, since it is a credential.
TOKEN_CACHE = Path.home() / ".cache" / "cosmos" / "openverse-token.json"
TOKEN_MARGIN = 600            # seconds before its expiry that a cached token is no longer used
INAT_API = "https://api.inaturalist.org/v1/observations"
INAT_ORIGINAL_IMAGE_PAGE = "https://www.inaturalist.org/photos/{}"
NASA_API = "https://images-api.nasa.gov/search"
NASA_ITEM_PAGE = "https://images.nasa.gov/details/{}"
NASA_GUIDELINES = "https://www.nasa.gov/nasa-brand-center/images-and-media/"

# Seconds between requests, per source; iNaturalist asks for about one per second.
PACE = {"openverse": 1.0, "inaturalist": 1.0, "nasa": 0.5}
PAGE_SIZE = 20
# A request that meets a dropped connection, a timeout, a TLS failure, a rate limit (429) or a
# server error (5xx) is tried again after each of these waits in turn (seconds): five tries over
# about two minutes, which rides out an outage of a minute or two. A Retry-After longer than the
# wait is honoured, up to RETRY_AFTER_MAX. Any other 4xx is final at once.
WAITS = (5, 15, 30, 60)
RETRY_AFTER_MAX = 60.0
RETRY_STATUS = (429, 500, 502, 503, 504)

OPENVERSE_LICENSES = {"by": ("CC-BY", "CC BY"), "by-sa": ("CC-BY-SA", "CC BY-SA"),
                      "cc0": ("CC0", "CC0"), "pdm": ("PD", "Public Domain Mark")}
INAT_LICENSES = {"cc0": ("CC0", "CC0"), "cc-by": ("CC-BY", "CC BY"), "cc-by-sa": ("CC-BY-SA", "CC BY-SA")}
SPDX_BUCKETS = (
    (re.compile(r"CC0-1\.0"), "CC0"),
    (re.compile(r"CC-BY-SA-\d\.\d(-[A-Z]+)?"), "CC-BY-SA"),
    (re.compile(r"CC-BY-\d\.\d(-[A-Z]+)?"), "CC-BY"),
    (re.compile(r"CC-PDDC|CC-PDM-1\.0|LicenseRef-PD(-[A-Za-z0-9.]+)*"), "PD"),
)
# Any of these in a NASA item means someone other than NASA may hold rights in it.
THIRD_PARTY = re.compile(
    r"©|\(c\)\s*\d{4}|\bcopyright|\bcourtesy\b|all rights reserved|used with permission"
    r"|getty images|\breuters\b|associated press|\bAP photo\b",
    re.IGNORECASE,
)
# A credit naming a partner (ESA, Caltech, a university, an institute or observatory) means
# the picture may not be NASA's alone to release; such items are dropped.
PARTNER = re.compile(r"\bESA\b|Caltech|Space Science Institute|Universit|Institut|Observator|\bSTScI\b|\bAURA\b|\bJAXA\b|\bCSA\b",
                     re.IGNORECASE)
IMAGE_EXT = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


class SourceError(RuntimeError):
    pass


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def mime_of(url: str) -> str:
    return IMAGE_EXT.get(Path(url.split("?", 1)[0]).suffix.lower(), "")


def tally() -> dict:
    """What send_with_backoff counts for one source: tries and the seconds spent in them (a slow
    network), tries made again and the seconds waited before them, 429s and the longest Retry-After
    asked for (rate limiting), and transport errors tried again (a failing network)."""
    return {"tries": 0, "seconds": 0.0, "retries": 0, "waited": 0.0, "429": 0, "retry_after_max": 0.0,
            "transport_retried": 0}


def _add(counts: dict, **more) -> None:
    for k, v in more.items():
        counts[k] = max(counts[k], v) if k == "retry_after_max" else round(counts[k] + v, 1)


def send_with_backoff(send, pace, counts: dict | None = None) -> httpx.Response:
    """The response of send(), each try made after pace() and tried again after the next of WAITS
    (or the server's Retry-After, when longer) on a transport error, a 429 or a 5xx. The last try's
    error is raised, as is any other 4xx at once (failure_cause gives its class). Every try and wait is
    counted in `counts` (tally())."""
    counts = tally() if counts is None else counts
    for wait in (*WAITS, None):
        pace()
        t0 = time.monotonic()
        try:
            resp = send()
        except httpx.TransportError:
            _add(counts, tries=1, seconds=time.monotonic() - t0)
            if wait is None:
                raise
            _add(counts, retries=1, waited=wait, transport_retried=1)
            time.sleep(wait)
            continue
        _add(counts, tries=1, seconds=time.monotonic() - t0)
        try:
            asked = float(resp.headers.get("Retry-After") or 0)
        except ValueError:
            asked = 0.0
        if resp.status_code == 429:
            _add(counts, **{"429": 1, "retry_after_max": asked})
        if resp.status_code in RETRY_STATUS and wait is not None:
            _add(counts, retries=1, waited=max(wait, min(RETRY_AFTER_MAX, asked)))
            time.sleep(max(wait, min(RETRY_AFTER_MAX, asked)))
            continue
        resp.raise_for_status()
        return resp


# The path to a source failed, not the source: a timeout, a refused, reset or dropped connection, a
# TLS or certificate failure, a proxy failure.
NETWORK_ERRORS = (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError, httpx.ProxyError)


def failure_cause(exc: BaseException) -> str:
    """The cause class of a request that failed after send_with_backoff: "network" (NETWORK_ERRORS),
    "rate-limit" (a 429 that outlasted the backoff) or "source" (the source answered with an error,
    such as 403, 404, 410 or a 5xx that outlasted the backoff, or with something unusable)."""
    if isinstance(exc, NETWORK_ERRORS):
        return "network"
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
        return "rate-limit"
    return "source"


def candidate(**fields) -> dict:
    """A candidate dict with every key a Commons candidate has, in the same order."""
    keys = ("file_title", "source", "origin", "source_url", "file_url", "thumb_url", "mime", "width", "height", "sha1",
            "license", "license_short", "license_evidence_url", "author", "title", "description", "credit")
    missing = set(keys) ^ set(fields)
    if missing:
        raise ValueError(f"candidate keys differ: {sorted(missing)}")
    return {k: fields[k] for k in keys}


class Client:
    """One HTTP client for the non-Commons sources: identifying User-Agent,
    per-source pacing, and every request tried again over about two minutes
    after a dropped connection, a rate limit or a server error (send_with_backoff),
    its tries and waits counted per source in `waits` (downloads as "<source> downloads")."""

    def __init__(self):
        self.http = httpx.Client(
            headers={"User-Agent": f"cosmos/{__version__}"},
            timeout=60.0, follow_redirects=True,
        )
        self._last: dict[str, float] = {}
        self._token = ""
        self.asked: dict[str, int] = {}             # searches asked per source, and the ones that failed (cause, error)
        self.failed: dict[str, list[dict]] = {}
        self.waits: dict[str, dict] = {}

    def _pace(self, source: str) -> None:
        wait = self._last.get(source, 0.0) + PACE.get(source, 0.5) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last[source] = time.monotonic()

    def get_json(self, source: str, url: str, params: dict, headers: dict | None = None) -> dict:
        resp = send_with_backoff(lambda: self.http.get(url, params=params, headers=headers or {}), lambda: self._pace(source),
                                 self.waits.setdefault(source, tally()))
        try:
            return resp.json()
        except ValueError as exc:
            raise SourceError(f"{url} returned non-JSON: {resp.text[:200]!r}") from exc

    def download(self, url: str, source: str) -> bytes:
        return send_with_backoff(lambda: self.http.get(url), lambda: self._pace(source),
                                 self.waits.setdefault(f"{source} downloads", tally())).content

    def openverse_token(self) -> str:
        """Bearer token from the client credentials (anonymous requests are refused): the one cached on
        the machine while it is still valid, else a new one, which is cached in turn."""
        if not self._token:
            try:
                cached = json.loads(TOKEN_CACHE.read_text(encoding="utf-8"))
                if cached.get("expires_at", 0) - TOKEN_MARGIN > time.time():
                    self._token = cached.get("access_token", "")
            except (OSError, ValueError):
                pass
        if not self._token:
            cid, secret = config.secret("OPENVERSE_CLIENT_ID"), config.secret("OPENVERSE_CLIENT_SECRET")
            if not cid or not secret:
                raise SourceError("OPENVERSE_CLIENT_ID / OPENVERSE_CLIENT_SECRET are not set")
            resp = send_with_backoff(lambda: self.http.post(OPENVERSE_TOKEN_API, data={
                "grant_type": "client_credentials", "client_id": cid, "client_secret": secret}), lambda: self._pace("openverse"),
                self.waits.setdefault("openverse", tally()))
            data = resp.json() or {}
            self._token = data.get("access_token", "")
            if not self._token:
                raise SourceError("Openverse returned no access token")
            try:
                TOKEN_CACHE.parent.mkdir(parents=True, exist_ok=True)
                tmp = TOKEN_CACHE.with_name(f"{TOKEN_CACHE.name}.{os.getpid()}")
                tmp.write_text(json.dumps({"access_token": self._token,
                                           "expires_at": time.time() + float(data.get("expires_in") or 3600)}), encoding="utf-8")
                os.replace(tmp, TOKEN_CACHE)
            except OSError:
                pass                    # the next process asks for a token of its own
        return self._token


def _search(client: Client, source: str, queries: list[str], cap: int, fetch, parse) -> list[dict]:
    """Run the queries in order until `cap` candidates are found; one query
    failing is logged, counted on the client and skipped."""
    out: list[dict] = []
    seen: set[str] = set()
    for q in queries:
        if len(out) >= cap:
            break
        client.asked[source] = client.asked.get(source, 0) + 1
        try:
            data = fetch(q)
        except (httpx.HTTPError, SourceError) as exc:
            client.failed.setdefault(source, []).append({"cause": failure_cause(exc), "error": f"{q!r}: {exc}"[:500]})
            print(f"  {source} {q!r}: {exc}")
            continue
        for c in parse(data, f"{source}:{q}"):
            if c["thumb_url"] not in seen:
                seen.add(c["thumb_url"])
                out.append(c)
    return out[:cap]


def openverse(client: Client, queries: list[str], cap: int, min_side: int) -> list[dict]:
    """Openverse images under by, by-sa, cc0 or pdm, Wikimedia excluded
    (Commons is searched directly)."""
    headers = {"Authorization": f"Bearer {client.openverse_token()}"}

    def fetch(q: str) -> dict:
        return client.get_json("openverse", OPENVERSE_API, {
            "q": q, "license": ",".join(OPENVERSE_LICENSES), "excluded_source": "wikimedia",
            "page_size": str(PAGE_SIZE)}, headers)

    def parse(data: dict, origin: str):
        for it in data.get("results") or []:
            provider = f"{it.get('source') or ''} {it.get('provider') or ''}".lower()
            lic = OPENVERSE_LICENSES.get((it.get("license") or "").lower())
            url = it.get("url") or ""
            w, h = it.get("width"), it.get("height")
            if "wikimedia" in provider or lic is None or not url or not it.get("foreign_landing_url"):
                continue
            if (it.get("filetype") or "jpg").lower() not in ("jpg", "jpeg", "png", "webp"):
                continue
            if w and h and max(w, h) < min_side:
                continue
            title = plain(it.get("title") or "") or str(it.get("id", ""))
            yield candidate(
                file_title=f"{it.get('source', 'openverse')}: {title}", source="openverse", origin=origin,
                source_url=it["foreign_landing_url"], file_url=url, thumb_url=url, mime=mime_of(url),
                width=w, height=h, sha1="", license=lic[0],
                license_short=f"{lic[1]} {it.get('license_version') or ''}".strip(),
                license_evidence_url=it["foreign_landing_url"], author=plain(it.get("creator") or ""),
                title=title, description="", credit=plain(it.get("attribution") or ""),
            )

    return _search(client, "openverse", queries, cap, fetch, parse)


def inaturalist(client: Client, queries: list[str], cap: int, min_side: int) -> list[dict]:
    """iNaturalist observation original images licensed cc0, cc-by or cc-by-sa (the
    licence is per original image, so each original image is checked on its own)."""

    def fetch(q: str) -> dict:
        return client.get_json("inaturalist", INAT_API, {
            "q": q, "original_image_license": ",".join(INAT_LICENSES), "original_images": "true",
            "order_by": "votes", "per_page": str(PAGE_SIZE)})

    def parse(data: dict, origin: str):
        for obs in data.get("results") or []:
            taxon, user = obs.get("taxon") or {}, obs.get("user") or {}
            name = " ".join(x for x in (taxon.get("preferred_common_name") or "", f"({taxon['name']})" if taxon.get("name") else "") if x)
            name = name or obs.get("species_guess") or f"observation {obs.get('id', '')}"
            for p in obs.get("original_images") or []:
                lic = INAT_LICENSES.get((p.get("license_code") or "").lower())
                url = p.get("url") or ""
                dims = p.get("original_dimensions") or {}
                w, h = dims.get("width"), dims.get("height")
                if lic is None or p.get("hidden") or "/square." not in url or not obs.get("uri"):
                    continue
                if w and h and max(w, h) < min_side:
                    continue
                large = url.replace("/square.", "/large.")
                yield candidate(
                    file_title=f"iNaturalist original image {p.get('id')}: {name}", source="inaturalist", origin=origin,
                    source_url=obs["uri"], file_url=url.replace("/square.", "/original."), thumb_url=large,
                    mime=mime_of(large), width=w, height=h, sha1="", license=lic[0], license_short=lic[1],
                    license_evidence_url=INAT_ORIGINAL_IMAGE_PAGE.format(p.get("id")),
                    author=plain(user.get("name") or user.get("login") or ""), title=name,
                    description=plain(obs.get("description") or ""), credit=plain(p.get("attribution") or ""),
                )

    return _search(client, "inaturalist", queries, cap, fetch, parse)


def _nasa_rendition(links: list[dict]) -> tuple[dict | None, dict | None]:
    """(the rendition to download, the original): ~large when there is one,
    else the original, else ~medium."""
    imgs = [l for l in links if l.get("render") == "image" and l.get("href")]
    orig = next((l for l in imgs if l.get("rel") == "canonical"), None)
    for pick in (next((l for l in imgs if "~large." in l["href"]), None), orig,
                 next((l for l in imgs if "~medium." in l["href"]), None)):
        if pick:
            return pick, orig or pick
    return None, None


def nasa(client: Client, queries: list[str], cap: int, min_side: int) -> list[dict]:
    """NASA Image and Video Library stills, public domain under the NASA
    media usage guidelines; an item that names another rights holder
    (copyright, courtesy of, ...) is dropped."""

    def fetch(q: str) -> dict:
        return client.get_json("nasa", NASA_API, {"q": q, "media_type": "image", "page_size": str(PAGE_SIZE)})

    def parse(data: dict, origin: str):
        for item in (data.get("collection") or {}).get("items") or []:
            meta = (item.get("data") or [{}])[0]
            nid = meta.get("nasa_id") or ""
            texts = [meta.get(k) or "" for k in ("title", "description", "description_508", "photographer", "secondary_creator")]
            texts += [str(k) for k in meta.get("keywords") or []]
            credits = [meta.get(k) or "" for k in ("photographer", "secondary_creator")]
            credits += re.findall(r"(?:image )?credit\s*:\s*([^\n.]+)", meta.get("description") or "", re.IGNORECASE)
            if (not nid or meta.get("media_type") != "image" or any(THIRD_PARTY.search(t) for t in texts)
                    or any(PARTNER.search(t) for t in credits)):
                continue
            pick, orig = _nasa_rendition(item.get("links") or [])
            if pick is None:
                continue
            w, h = orig.get("width"), orig.get("height")
            if w and h and max(w, h) < min_side:
                continue
            page = NASA_ITEM_PAGE.format(nid)
            title = plain(meta.get("title") or "") or nid
            credit = "; ".join(plain(meta.get(k) or "") for k in ("photographer", "secondary_creator", "center") if meta.get(k))
            yield candidate(
                file_title=f"NASA {nid}: {title}", source="nasa", origin=origin,
                source_url=page, file_url=orig["href"], thumb_url=pick["href"], mime=mime_of(pick["href"]),
                width=w, height=h, sha1="", license="PD",
                license_short="Public domain (NASA media usage guidelines; no other rights holder named in the item)",
                license_evidence_url=page,
                author=plain(meta.get("photographer") or meta.get("secondary_creator") or f"NASA {meta.get('center') or ''}".strip()),
                title=title, description=plain(meta.get("description") or ""), credit=credit,
            )

    return _search(client, "nasa", queries, cap, fetch, parse)


# ---------------------------------------------------------------- local images


def spdx_bucket(spdx: str) -> str | None:
    """Licence bucket of an SPDX identifier, or None when it is off the whitelist."""
    for pattern, bucket in SPDX_BUCKETS:
        if pattern.fullmatch((spdx or "").strip()):
            return bucket
    return None


def licensing_record(path: Path) -> dict:
    """The asset entry of a licensing record :
    the one named 'scene', or the only one."""
    rec = json.loads(path.read_text(encoding="utf-8"))
    assets = rec.get("assets") if isinstance(rec, dict) else None
    if not isinstance(assets, dict) or not assets:
        raise SourceError(f"{path.name} is not a licensing record (no assets)")
    asset = assets.get("scene") or (next(iter(assets.values())) if len(assets) == 1 else None)
    if not isinstance(asset, dict):
        raise SourceError(f"{path.name} holds several assets and none is named 'scene'")
    return asset


def local_candidate(asset: dict, original_image_name: str, record_name: str) -> dict:
    """Candidate for a local image from its licensing record; refuses a
    licence off the whitelist and a record that flags non-commercial use or
    forbids derivatives. The file fields are filled once the image is stored."""
    spdx = (asset.get("license_spdx") or "").strip()
    bucket = spdx_bucket(spdx)
    if bucket is None:
        raise SourceError(f"licence {spdx or '(none)'!r} is not public domain, CC0, CC BY or CC BY-SA")
    if asset.get("noncommercial") or asset.get("derivatives_permitted") is False:
        raise SourceError("the record flags non-commercial use or forbids derivatives")
    page = (asset.get("source_page") or "").strip()
    if not page:
        raise SourceError("the record names no source_page, so the licence cannot be checked")
    title = plain(asset.get("title_on_source") or "") or original_image_name
    status = (asset.get("verification") or {}).get("status") or "not stated"
    return candidate(
        file_title=title, source="local", origin=f"local:{record_name}", source_url=page,
        file_url=asset.get("source_file_url") or "", thumb_url="", mime="", width=None, height=None, sha1="",
        license=bucket, license_short=spdx, license_evidence_url=page, author=plain(asset.get("author") or ""),
        title=title, description="", credit=f"licensing record {record_name}; verification: {status}",
    )
