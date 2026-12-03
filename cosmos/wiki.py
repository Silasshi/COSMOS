"""MediaWiki API and Wikidata SPARQL client.

Etiquette is code, not convention: requests carry an identifying User-Agent, are
throttled, and send and respect `maxlag`. Every request's parameters are appended
verbatim to a fetch log, and every page text lands in an on-disk cache so re-runs are deterministic and free.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import httpx

from . import __version__

API_URL = "https://en.wikipedia.org/w/api.php"
SPARQL_URL = "https://query.wikidata.org/sparql"
MIN_INTERVAL_S = 0.5
MAXLAG = 5


class WikiClient:
    def __init__(self, pages_dir: Path, timeout: float = 60.0):
        self.pages_dir = pages_dir
        self.pages_dir.mkdir(parents=True, exist_ok=True)
        self._log_path = pages_dir / "fetch-log.jsonl"
        self._last_request = 0.0
        self._client = httpx.Client(
            headers={"User-Agent": f"cosmos/{__version__}"},
            timeout=timeout,
            follow_redirects=True,
        )

    # -- transport ---------------------------------------------------------

    def _throttle(self) -> None:
        wait = self._last_request + MIN_INTERVAL_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _log(self, endpoint: str, params: dict) -> None:
        line = json.dumps(
            {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "endpoint": endpoint, "params": params},
            ensure_ascii=False,
        )
        with self._log_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")

    def api_get(self, params: dict) -> dict:
        full = {"format": "json", "formatversion": "2", "maxlag": str(MAXLAG), **params}
        for attempt in range(5):
            self._throttle()
            self._log(API_URL, full)
            resp = self._client.get(API_URL, params=full)
            resp.raise_for_status()
            data = resp.json()
            error = data.get("error")
            if error and error.get("code") == "maxlag":
                time.sleep(int(resp.headers.get("Retry-After", "5")))
                continue
            if error:
                raise RuntimeError(f"MediaWiki API error: {error}")
            if data.get("warnings"):
                # e.g. TextExtracts silently truncating a very long page -
                # provenance requires the warning on record.
                self._log(API_URL + "#warnings", {"request": full, "warnings": data["warnings"]})
            return data
        raise RuntimeError("MediaWiki API: gave up after repeated maxlag responses")

    def api_get_continued(self, params: dict) -> list[dict]:
        """Run a query through all continuation pages; returns each page of results."""
        pages, cont = [], {}
        while True:
            data = self.api_get({**params, **cont})
            pages.append(data)
            if "continue" not in data:
                return pages
            cont = data["continue"]

    def sparql(self, query: str) -> list[dict]:
        self._throttle()
        self._log(SPARQL_URL, {"query": query})
        last = "no attempt"
        for attempt in range(5):
            try:
                resp = self._client.post(
                    SPARQL_URL,
                    data={"query": query},
                    headers={"Accept": "application/sparql-results+json"},
                )
            except httpx.TimeoutException:
                last = "timeout"
                time.sleep(5 * (attempt + 1))
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                last = f"HTTP {resp.status_code}"
                time.sleep(int(resp.headers.get("Retry-After", str(5 * (attempt + 1)))))
                continue
            resp.raise_for_status()
            return resp.json()["results"]["bindings"]
        raise RuntimeError(f"SPARQL endpoint: gave up after repeated failures (last: {last})")

    # -- queries -----------------------------------------------------------

    def list_page_links(self, title: str) -> list[str]:
        titles: list[str] = []
        for data in self.api_get_continued(
            {"action": "query", "titles": title, "prop": "links", "plnamespace": "0", "pllimit": "max"}
        ):
            for page in data.get("query", {}).get("pages", []):
                titles.extend(link["title"] for link in page.get("links", []))
        return titles

    def category_members(self, root: str, depth: int) -> list[str]:
        """Breadth-first scan of a category tree, depth-limited to stay on topic."""
        seen_cats, titles, frontier = {root}, [], [(root, 0)]
        while frontier:
            cat, level = frontier.pop(0)
            for data in self.api_get_continued(
                {
                    "action": "query",
                    "list": "categorymembers",
                    "cmtitle": cat,
                    "cmtype": "page|subcat",
                    "cmlimit": "max",
                }
            ):
                for member in data.get("query", {}).get("categorymembers", []):
                    name = member["title"]
                    if name.startswith("Category:"):
                        if level + 1 <= depth and name not in seen_cats:
                            seen_cats.add(name)
                            frontier.append((name, level + 1))
                    else:
                        titles.append(name)
        return titles

    def page_meta(self, titles: list[str]) -> tuple[dict[str, dict], dict[str, str]]:
        """Batched page metadata keyed by canonical title, plus the redirect
        map (queried title -> canonical title)."""
        meta: dict[str, dict] = {}
        redirects: dict[str, str] = {}
        for i in range(0, len(titles), 50):
            batch = titles[i : i + 50]
            data = self.api_get(
                {
                    "action": "query",
                    "titles": "|".join(batch),
                    "prop": "pageprops",
                    "ppprop": "wikibase_item|disambiguation",
                    "redirects": "1",
                }
            )
            query = data.get("query", {})
            for entry in query.get("redirects", []) + query.get("normalized", []):
                redirects[entry["from"]] = entry["to"]
            for page in query.get("pages", []):
                props = page.get("pageprops", {})
                meta[page["title"]] = {
                    # An invalid title (illegal characters) is no page either.
                    "missing": bool(page.get("missing")) or bool(page.get("invalid")),
                    "qid": props.get("wikibase_item", ""),
                    "disambiguation": "disambiguation" in props,
                }
        # Chase normalized -> redirected chains to a fixed point.
        for src in list(redirects):
            dest = redirects[src]
            while dest in redirects and redirects[dest] != dest:
                dest = redirects[dest]
            redirects[src] = dest
        return meta, redirects

    def intro_extracts(self, titles: list[str]) -> dict[str, str]:
        intros: dict[str, str] = {}
        for i in range(0, len(titles), 20):
            batch = titles[i : i + 20]
            data = self.api_get(
                {
                    "action": "query",
                    "titles": "|".join(batch),
                    "prop": "extracts",
                    "exintro": "1",
                    "explaintext": "1",
                    "exlimit": "max",
                    "redirects": "1",
                }
            )
            for page in data.get("query", {}).get("pages", []):
                intros[page["title"]] = page.get("extract", "") or ""
        return intros

    def full_extract(self, title: str) -> str:
        """Full-page plain text, cached on disk keyed by title."""
        key = hashlib.sha256(title.encode("utf-8")).hexdigest()
        cache = self.pages_dir / f"{key}.json"
        if cache.exists():
            return json.loads(cache.read_text(encoding="utf-8"))["text"]
        data = self.api_get(
            {
                "action": "query",
                "titles": title,
                "prop": "extracts",
                "explaintext": "1",
                "exlimit": "1",
                "redirects": "1",
            }
        )
        pages = data.get("query", {}).get("pages", [])
        text = pages[0].get("extract", "") if pages else ""
        payload = {
            "title": title,
            "fetched_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "text": text or "",
        }
        cache.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8", newline="\n")
        return text or ""

    def resolve_title(self, title: str) -> tuple[str, bool]:
        """Follow redirects; returns (canonical title, exists). Red links resolve
        to exists=False."""
        data = self.api_get({"action": "query", "titles": title, "redirects": "1"})
        pages = data.get("query", {}).get("pages", [])
        if not pages:
            return title, False
        page = pages[0]
        return page.get("title", title), not page.get("missing")

    def instance_of(self, qids: list[str]) -> dict[str, set[str]]:
        """Batched P31 lookup used by metadata kill rules."""
        result: dict[str, set[str]] = {q: set() for q in qids}
        for i in range(0, len(qids), 200):
            batch = " ".join(f"wd:{q}" for q in qids[i : i + 200])
            rows = self.sparql(
                f"SELECT ?item ?class WHERE {{ VALUES ?item {{ {batch} }} ?item wdt:P31 ?class. }}"
            )
            for row in rows:
                item = row["item"]["value"].rsplit("/", 1)[-1]
                cls = row["class"]["value"].rsplit("/", 1)[-1]
                result.setdefault(item, set()).add(cls)
        return result
