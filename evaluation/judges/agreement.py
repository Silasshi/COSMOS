"""How far two judges of different companies agree on the same explanations.

Each judge's record gives a category (or the fields of the correct-answer judge) for a unit; the agreement is the share
of units on which the two give the same label and Cohen's kappa, per field and over the pooled units. Units a judge
failed the checks on are left out of both.
"""

from __future__ import annotations

from collections import Counter

from cosmos.stats import kappa

from . import explanations as E


def label(rec: dict, field: str) -> str:
    """The label a record gives: the category, or one field of the correct-answer judge's reply."""
    p = rec["payload"]
    return E.category(p) if field == "category" else p.get(field, "").strip().lower()


def agreement(a: dict[str, dict], b: dict[str, dict], fields: tuple[str, ...] = ("category",)) -> dict:
    """a, b: each judge's records by unit key. Per field: n, raw agreement, kappa, and the labels the judges disagreed
    between."""
    keys = sorted(k for k in a.keys() & b.keys() if not a[k]["check_errors"] and not b[k]["check_errors"])
    out = {}
    for f in fields:
        x, y = [label(a[k], f) for k in keys], [label(b[k], f) for k in keys]
        out[f] = {"n": len(keys), "raw": round(sum(i == j for i, j in zip(x, y)) / len(keys), 3) if keys else None,
                  "kappa": kappa(x, y),
                  "disagreements": dict(Counter(" / ".join(sorted((i, j))) for i, j in zip(x, y) if i != j).most_common())}
    return out
