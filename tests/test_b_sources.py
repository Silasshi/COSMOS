"""The page's own images in other languages: only Commons-hosted files, in a fixed order of
editions; they share the page's room in the pool after the English article's images, and are never
pruned by query. Each edition is a request of its own, so one that fails costs only its images; the
source fails as a whole only when every request of it failed, a lookup (langlinks, the Openverse
token) counting only when it fails, or when at least half its requests or downloads failed by the
network; each failure is classed by its cause. Every request rides out a short outage and keeps its
pacing. No network."""

import csv
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from cosmos import config  # noqa: E402
from test_b_shim import dr, patch  # noqa: E402
from construction.b_deduction import sources  # noqa: E402


def test_other_language_images_keep_commons_files_only(monkeypatch):
    commons = dr.Commons()
    asked, whats = [], []

    def fake_get(url, params):
        asked.append((url, params.get("prop")))
        if params.get("prop") == "langlinks":
            return {"query": {"pages": [{"langlinks": [{"lang": "fr", "title": "Fente de dessiccation"},
                                                      {"lang": "de", "title": "Trockenriss"}, {"lang": "xx", "title": "X"}]}]}}
        if params.get("prop") == "images":
            lang = url.split("//")[1].split(".")[0]
            prefix = {"de": "Datei", "fr": "Fichier"}[lang]
            return {"query": {"pages": [{"images": [{"title": f"{prefix}:Riss {lang}.jpg"}, {"title": f"{prefix}:Shared.jpg"},
                                                    {"title": f"{prefix}:Map.svg"}]}]}}
        if params.get("iiprop") == "size":
            return {"query": {"pages": [{"title": t, "imagerepository": "local" if "Riss fr" in t else "shared"}
                                        for t in params["titles"].split("|")]}}
        raise AssertionError(params)

    monkeypatch.setattr(commons, "_get", fake_get)
    monkeypatch.setattr(commons, "_imageinfo_pages", lambda params: [{"title": t} for t in params["titles"].split("|")])
    out = commons.other_language_images("Mudcrack", lambda what, fn, lookup=False: (whats.append(what), fn()))
    assert out == [("de", {"title": "File:Riss de.jpg"}), ("de", {"title": "File:Shared.jpg"})]   # fr's own upload is left out
    assert [u for u, p in asked if p == "images"] == ["https://de.wikipedia.org/w/api.php", "https://fr.wikipedia.org/w/api.php"]
    assert whats == ["langlinks", "de page images", "fr page images"]                              # one request per edition


def test_page_images_in_any_language_are_never_pruned():
    cands = [{"origin": o, "source": "commons", "original_image_id": o} for o in ("page", "page:fr", "search:q", "category:C")]
    assert list(dr.by_query(cands)) == ["search:q", "category:C"]


def _page(title):
    return {"title": f"File:{title}.jpg", "imageinfo": [{
        "mime": "image/jpeg", "width": 2000, "height": 1500, "url": f"https://u/{title}.jpg", "thumburl": f"https://t/{title}.jpg",
        "descriptionurl": f"https://c/{title}", "sha1": title, "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}}}]}


def test_the_page_share_takes_the_english_images_first_then_other_languages(monkeypatch, tmp_path):
    ws = tmp_path / "ws"
    (ws / "data-filtering").mkdir(parents=True)
    with (ws / "data-filtering" / "pair.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["phen_id", "phenomenon", "discipline", "defining_feature", "variable", "variable_quote", "source_url"])
        w.writerow(["phen-1", "Mudcrack", "earth science", "f", "v", "q", "https://en.wikipedia.org/wiki/Mudcrack"])
    d = ws / "scene-design" / "runs" / "phen-1"
    d.mkdir(parents=True)
    (d / dr.F_EXP).write_text(json.dumps({"payload": {"queries": ["mud cracks"], "categories": ["Mudcracks"]}}), encoding="utf-8")

    class FakeCommons:
        waits = {}

        def __init__(self):
            pass

        def page_images(self, title):
            return [_page(f"en{i}") for i in range(3)]

        def other_language_images(self, title, ask):
            return [("de", _page("en0"))] + [("de", _page(f"de{i}")) for i in range(10)]   # en0 is in both

        def category(self, cat, n):
            return [_page(f"cat{i}") for i in range(n)]

        def search(self, q, n):
            return [_page(f"search{i}") for i in range(n)]

        def download(self, url):
            return url.encode()

    def admit(c, blob, cdir, kept, near_dups=True):
        c.update({"original_image_id": f"{len(kept):064d}", "local_file": f"{len(kept)}.jpg"})
        kept.append(c)
        return ""

    monkeypatch.setattr(config, "workspace", lambda: ws)
    patch(monkeypatch, "Commons", FakeCommons)
    patch(monkeypatch, "admit", admit)
    monkeypatch.setattr(sources, "Client", lambda: SimpleNamespace(asked={}, failed={}, waits={}))
    for name in ("openverse", "inaturalist", "nasa"):
        monkeypatch.setattr(sources, name, lambda client, queries, cap, min_side: [])
    dr.cmd_fetch(SimpleNamespace(phen="Mudcrack", limit=dr.ORIGINAL_IMAGE_BATCH, more=False))
    cands = dr.load_candidates(d)
    page = [c["origin"] for c in cands if dr.pool_bucket(c) == "page"]
    assert len(cands) == dr.ORIGINAL_IMAGE_BATCH
    assert page == ["page"] * 3 + ["page:de"] * (dr.pool_caps(dr.ORIGINAL_IMAGE_BATCH)["page"] - 3)   # English first; never past the share
    assert [c["file_title"] for c in cands if c["origin"] == "page:de"][0] == "File:de0.jpg"     # en0 is not taken twice


def test_commons_categories_and_searches_take_turns(monkeypatch, tmp_path):
    """A broad category no longer fills the Commons room before the searches get in: every category
    and every search is asked, and the pool takes one candidate from each in turn, categories first
    within a round; an original image two of them found counts once, for the first."""
    d = fetch_ws(tmp_path, monkeypatch)
    exp = {"payload": {"queries": ["q1", "q2"], "categories": ["Broad", "Narrow"]}}
    (d / dr.F_EXP).write_text(json.dumps(exp), encoding="utf-8")
    asked = []

    class FakeCommons:
        waits = {}

        def __init__(self):
            pass

        page_images = staticmethod(lambda title: [])
        other_language_images = staticmethod(lambda title, ask: [])
        download = staticmethod(lambda url: url.encode())

        @staticmethod
        def category(cat, n):
            asked.append(cat)
            return [_page(f"{cat}{i}") for i in range(n if cat == "Broad" else 2)]

        @staticmethod
        def search(q, n):
            asked.append(q)
            return ([_page("Broad1")] if q == "q1" else []) + [_page(f"{q}-{i}") for i in range(n)]

    patch(monkeypatch, "Commons", FakeCommons)
    dr.cmd_fetch(SimpleNamespace(phen="Mudcrack", limit=10, more=False))
    assert asked == ["Broad", "Narrow", "q1", "q2"]               # every search is asked, however much the categories found
    cands = dr.load_candidates(d)
    assert [c["file_title"][5:-4] for c in cands] == [
        "Broad0", "Narrow0", "Broad1", "q2-0",                     # round 1: q1's first is Broad1, which it finds first
        "Narrow1", "q1-0", "q2-1",                                 # round 2: Broad's Broad1 is already in
        "Broad2", "q1-1", "q2-2"]                                  # round 3: Narrow has run out
    assert cands[2]["origin"] == "search:q1"


# ---------------------------------------------------------------- a request that fails within a source


def fetch_ws(tmp_path, monkeypatch) -> Path:
    """One phenomenon with its expectation sheet; Openverse, iNaturalist and NASA find nothing."""
    ws = tmp_path / "ws"
    (ws / "data-filtering").mkdir(parents=True)
    with (ws / "data-filtering" / "pair.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["phen_id", "phenomenon", "discipline", "defining_feature", "variable", "variable_quote", "source_url"])
        w.writerow(["phen-1", "Mudcrack", "earth science", "f", "v", "q", "https://en.wikipedia.org/wiki/Mudcrack"])
    d = ws / "scene-design" / "runs" / "phen-1"
    d.mkdir(parents=True)
    (d / dr.F_EXP).write_text(json.dumps({"payload": {"queries": ["mud cracks"], "categories": ["Mudcracks"]}}), encoding="utf-8")

    def admit(c, blob, cdir, kept, near_dups=True):
        c.update({"original_image_id": f"{len(kept):064d}", "local_file": f"{len(kept)}.jpg"})
        kept.append(c)
        return ""

    monkeypatch.setattr(config, "workspace", lambda: ws)
    patch(monkeypatch, "admit", admit)
    monkeypatch.setattr(sources, "Client", lambda: SimpleNamespace(asked={}, failed={}, waits={}))
    for name in ("openverse", "inaturalist", "nasa"):
        monkeypatch.setattr(sources, name, lambda client, queries, cap, min_side: [])
    return d


def not_found(host):
    req = httpx.Request("GET", f"https://{host}.wikipedia.org/w/api.php")
    return httpx.HTTPStatusError("404 Not Found", request=req, response=httpx.Response(404, request=req))


def commons_with_hosts_down(down: set[str], editions=("de", "fr", "es"), error=None):
    """Commons whose requests to the hosts in `down` (en: the langlinks lookup; or an edition's
    language) cannot connect, or fail with error(host) when given. Each of the editions shows one
    file held on Commons."""

    class PartlyDown(dr.Commons):
        def _get(self, url, params):
            host = url.split("//")[1].split(".")[0]
            if host in down:
                raise error(host) if error else httpx.ConnectError(f"[WinError 10060] {host} did not respond")
            if params.get("prop") == "langlinks":
                return {"query": {"pages": [{"langlinks": [{"lang": x, "title": f"Page {x}"} for x in editions]}]}}
            if params.get("prop") == "images":
                return {"query": {"pages": [{"images": [{"title": f"Datei:{host}0.jpg"}]}]}}
            return {"query": {"pages": [{"title": t, "imagerepository": "shared"} for t in params["titles"].split("|")]}}

        def _imageinfo_pages(self, params):
            return [_page(t.split(":", 1)[1][:-4]) for t in params["titles"].split("|")]

        def page_images(self, title):
            return [_page("en0")]

        def category(self, cat, n):
            return [_page(f"cat{i}") for i in range(n)]

        def search(self, q, n):
            return [_page(f"search{i}") for i in range(n)]

        def download(self, url):
            return url.encode()

    return PartlyDown


ALL = ("de", "fr", "es")


@pytest.mark.parametrize("editions, down, error, asked, failed, whole", [
    (ALL, set(), None, 3, [], False),
    (ALL, {"fr"}, None, 3, ["fr"], False),                        # one edition down: recorded, the others still count
    (ALL, {"de", "fr"}, None, 3, ["de", "fr"], True),              # most failed by the network: it must not thin the pool
    (ALL, {"de", "fr"}, not_found, 3, ["de", "fr"], False),        # most failed by the source itself: recorded only
    (ALL, {"de", "fr", "es"}, not_found, 3, ["de", "fr", "es"], True),   # every edition asked failed: the source gave nothing
    (ALL, {"en"}, None, 1, ["langlinks"], True),                  # the langlinks lookup failed: it counts, as the only request
    ((), set(), None, 0, [], False),                              # no other edition: nothing to ask, nothing failed
])
def test_each_other_language_edition_is_a_request_of_its_own(tmp_path, monkeypatch, editions, down, error, asked, failed, whole):
    d = fetch_ws(tmp_path, monkeypatch)
    patch(monkeypatch, "Commons", commons_with_hosts_down(down, editions, error))
    args = SimpleNamespace(phen="phen-1", limit=dr.ORIGINAL_IMAGE_BATCH, more=False)
    if whole:
        with pytest.raises(SystemExit) as exc:
            dr.cmd_fetch(args)
        assert exc.value.code == dr.EXIT_UNREACHABLE
    else:
        dr.cmd_fetch(args)
    rec = json.loads((d / dr.F_FETCH).read_text(encoding="utf-8"))
    req = rec["requests"]["page-langs"]
    assert req["asked"] == asked                                                     # a langlinks lookup that answered is not counted
    assert [f["error"].split(" ", 1)[0].rstrip(":") for f in req["failed"]] == failed   # each failure names its language
    assert {f["cause"] for f in req["failed"]} <= {"source" if error else "network"}      # and its cause
    assert rec["unreachable"] == (["page-langs"] if whole else [])
    assert rec["unreachable_causes"] == ({"page-langs": "source" if error else "network"} if whole else {})
    got = sorted(c["origin"] for c in dr.load_candidates(d) if c["origin"].startswith("page:"))
    assert got == sorted(f"page:{x}" for x in editions if x not in down and "en" not in down)


@pytest.mark.parametrize("token_down, searches_down, asked, whole", [
    (False, False, 1, False),
    (False, True, 1, True),                                 # the token answered, every search failed: unreachable
    (True, False, 1, True),                                 # the token failed: it counts, as the only request
])
def test_the_openverse_token_counts_only_when_it_fails(tmp_path, monkeypatch, token_down, searches_down, asked, whole):
    real = sources.openverse
    d = fetch_ws(tmp_path, monkeypatch)
    monkeypatch.setattr(sources, "openverse", real)
    patch(monkeypatch, "Commons", commons_with_hosts_down(set()))

    class FakeClient:
        def __init__(self):
            self.asked, self.failed, self.waits = {}, {}, {}

        def openverse_token(self):
            if token_down:
                raise httpx.ConnectError("[WinError 10060] token request")
            return "tok"

        def get_json(self, source, url, params, headers=None):
            if searches_down:
                raise httpx.ConnectError("[WinError 10060] search")
            return {"results": []}

    monkeypatch.setattr(sources, "Client", FakeClient)
    args = SimpleNamespace(phen="phen-1", limit=dr.ORIGINAL_IMAGE_BATCH, more=False)
    if whole:
        with pytest.raises(SystemExit) as exc:
            dr.cmd_fetch(args)
        assert exc.value.code == dr.EXIT_UNREACHABLE
    else:
        dr.cmd_fetch(args)
    rec = json.loads((d / dr.F_FETCH).read_text(encoding="utf-8"))
    assert rec["requests"]["openverse"]["asked"] == asked and len(rec["requests"]["openverse"]["failed"]) == (asked if whole else 0)
    assert rec["unreachable"] == (["openverse"] if whole else [])


@pytest.mark.parametrize("reply, cause", [
    (httpx.ConnectTimeout("timed out"), "network"),
    (httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"), "network"),
    (httpx.ReadError("[WinError 10054] connection reset"), "network"),
    (httpx.RemoteProtocolError("Server disconnected without sending a response."), "network"),
    (429, "rate-limit"),                                    # still refused after the backoff
    (503, "source"),                                        # a server error that outlasted the backoff
    (404, "source"), (403, "source"), (410, "source"),      # final at once
])
def test_a_failed_request_is_classed_by_its_cause(monkeypatch, reply, cause):
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)
    req = httpx.Request("GET", "https://commons.example/api")

    def send():
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(reply, request=req)

    with pytest.raises(httpx.HTTPError) as exc:
        sources.send_with_backoff(send, lambda: None)
    assert sources.failure_cause(exc.value) == cause
    assert sources.failure_cause(RuntimeError("returned non-JSON")) == sources.failure_cause(sources.SourceError("x")) == "source"


@pytest.mark.parametrize("error, unreachable", [
    (lambda url: httpx.ReadTimeout(f"{url} timed out"), True),     # half the downloads lost to the network
    (lambda url: not_found("upload"), False),                       # half gone at the source: recorded only
])
def test_each_failed_download_is_recorded_with_its_cause(tmp_path, monkeypatch, error, unreachable):
    d = fetch_ws(tmp_path, monkeypatch)

    class CategoryFilesFail(commons_with_hosts_down(set())):
        def download(self, url):
            if "/cat" in url:                               # every other Commons candidate (categories and searches take turns)
                raise error(url)
            return url.encode()

    patch(monkeypatch, "Commons", CategoryFilesFail)
    args = SimpleNamespace(phen="phen-1", limit=dr.ORIGINAL_IMAGE_BATCH, more=False)
    if unreachable:
        with pytest.raises(SystemExit) as exc:
            dr.cmd_fetch(args)
        assert exc.value.code == dr.EXIT_UNREACHABLE
    else:
        dr.cmd_fetch(args)
    rec = json.loads((d / dr.F_FETCH).read_text(encoding="utf-8"))
    got = rec["downloads"]["commons"]
    assert got["failed"] and 2 * got["failed"] >= got["tried"] and got["failed"] < got["tried"]
    assert got["causes"] == {"network" if unreachable else "source": got["failed"]}
    assert rec["downloads"]["page"]["causes"] == {}
    assert rec["unreachable"] == (["commons downloads"] if unreachable else [])
    assert rec["unreachable_causes"] == ({"commons downloads": "network"} if unreachable else {})
    assert dr.unreachable_detail(rec) == ("commons downloads (network)" if unreachable else "")


# ---------------------------------------------------------------- riding out a short outage


class Clock:
    """time.monotonic and time.sleep for one test: a sleep moves the clock on, nobody waits."""

    def __init__(self):
        self.now, self.slept = 1000.0, []

    def monotonic(self):
        return self.now

    def sleep(self, s):
        self.slept.append(round(s, 3))
        self.now += s


@pytest.fixture(autouse=True)
def token_cache(tmp_path, monkeypatch):
    """Every test has a token cache of its own, never the machine's."""
    path = tmp_path / "openverse-token.json"
    monkeypatch.setattr(sources, "TOKEN_CACHE", path)
    return path


@pytest.fixture()
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(sources.time, "monotonic", c.monotonic)
    monkeypatch.setattr(sources.time, "sleep", c.sleep)
    return c


def replies(*answers):
    """An HTTP client whose requests get the answers in turn: an exception to raise, a status code,
    or (status code, Retry-After seconds). Returns (client, the requests it saw)."""
    seen = []

    def handler(request):
        seen.append(request)
        a = answers[len(seen) - 1]
        if isinstance(a, Exception):
            raise a
        code, after = a if isinstance(a, tuple) else (a, None)
        return httpx.Response(code, headers={} if after is None else {"Retry-After": str(after)},
                              json={"ok": 1, "access_token": "tok"})

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_a_wikimedia_request_rides_out_a_short_outage_and_keeps_its_pacing(clock):
    commons = dr.Commons()
    commons.client, seen = replies(httpx.ConnectError("[WinError 10060] no answer"),
                                   httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] hostname mismatch"), (429, 40), 503, 200)
    assert commons._get("https://de.wikipedia.org/w/api.php", {})["ok"] == 1
    assert len(seen) == 5 and clock.slept == [5, 15, 40, 60]           # the waits in turn; a longer Retry-After wins
    commons.client, seen = replies(200)
    commons._get("https://fr.wikipedia.org/w/api.php", {})
    assert clock.slept[4:] == [0.5]                                     # the next request still keeps its distance


def test_a_request_gives_up_after_about_two_minutes_and_never_retries_another_4xx(clock):
    commons = dr.Commons()
    commons.client, seen = replies(*[httpx.ConnectTimeout("timed out")] * 5)
    with pytest.raises(httpx.ConnectTimeout):
        commons.download("https://upload.wikimedia.org/x.jpg")
    assert len(seen) == 5 and clock.slept == [5, 15, 30, 60]           # five tries over 110 seconds
    commons.client, seen = replies(404)
    with pytest.raises(httpx.HTTPStatusError):
        commons.download("https://upload.wikimedia.org/y.jpg")
    assert len(seen) == 1 and clock.slept[4:] == [0.5]                  # final at once: only the pacing


def test_one_openverse_token_serves_every_process_until_shortly_before_it_expires(clock, monkeypatch, token_cache):
    monkeypatch.setattr(sources.config, "secret", lambda name: "x")
    first = sources.Client()
    first.http, seen = replies(200)
    assert first.openverse_token() == "tok" and len(seen) == 1
    second = sources.Client()                                     # another process: no request at all
    second.http, seen = replies()
    assert second.openverse_token() == "tok" and seen == []
    cached = json.loads(token_cache.read_text(encoding="utf-8"))
    token_cache.write_text(json.dumps(dict(cached, expires_at=sources.time.time() + 60)), encoding="utf-8")
    third = sources.Client()                                      # about to expire: asks for a new one
    third.http, seen = replies(200)
    assert third.openverse_token() == "tok" and len(seen) == 1


def test_the_other_sources_ride_out_an_outage_the_same_way(clock, monkeypatch):
    monkeypatch.setattr(sources.config, "secret", lambda name: "x")
    client = sources.Client()
    client.http, seen = replies(httpx.ConnectError("[WinError 10060] no answer"), 200, (429, 600), 200)
    assert client.openverse_token() == "tok"                            # the token request is tried again too
    assert client.get_json("nasa", sources.NASA_API, {"q": "aurora"})["ok"] == 1
    assert [r.method for r in seen] == ["POST", "POST", "GET", "GET"]
    assert clock.slept == [5, sources.RETRY_AFTER_MAX]                  # a Retry-After is honoured up to its cap
