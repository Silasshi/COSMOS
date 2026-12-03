"""Offline stand-ins for the network clients."""

from __future__ import annotations


class FakeWiki:
    """Duck-types the WikiClient surface the pipeline uses."""

    def __init__(
        self,
        pages: dict[str, str] | None = None,
        existing_titles: set[str] | None = None,
        list_links: dict[str, list[str]] | None = None,
        category_pages: dict[str, list[str]] | None = None,
        sparql_titles: list[str] | None = None,
        meta: dict[str, dict] | None = None,
        redirects: dict[str, str] | None = None,
        intros: dict[str, str] | None = None,
        p31: dict[str, set[str]] | None = None,
    ):
        self.pages = pages or {}
        self.existing = existing_titles if existing_titles is not None else set(self.pages)
        self.list_links = list_links or {}
        self.category_pages = category_pages or {}
        self.sparql_titles = sparql_titles or []
        self.meta = meta or {}
        self.redirects = redirects or {}
        self.intros = intros or {}
        self.p31 = p31 or {}

    def list_page_links(self, title):
        return list(self.list_links.get(title, []))

    def category_members(self, root, depth):
        return list(self.category_pages.get(root, []))

    def sparql(self, query):
        if "?c wdt:P279" in query:
            return []  # no subclasses: the class tree is just the root
        return [
            {"article": {"value": "https://en.wikipedia.org/wiki/" + t.replace(" ", "_")}}
            for t in self.sparql_titles
        ]

    def page_meta(self, titles):
        meta = {
            self.redirects.get(t, t): self.meta.get(
                self.redirects.get(t, t), {"missing": False, "qid": "", "disambiguation": False}
            )
            for t in titles
        }
        return meta, dict(self.redirects)

    def intro_extracts(self, titles):
        return {t: self.intros.get(t, "") for t in titles}

    def instance_of(self, qids):
        return {q: set(self.p31.get(q, set())) for q in qids}

    def full_extract(self, title):
        return self.pages.get(title, "")

    def resolve_title(self, title):
        target = self.redirects.get(title, title)
        return target, target in self.existing
