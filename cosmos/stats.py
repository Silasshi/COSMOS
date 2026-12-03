"""Statistics shared by the scoring and the paper's tables: agreement, rank correlation,
signal detection and bootstrap intervals over phenomena."""

from __future__ import annotations

import random
from collections import Counter
from statistics import NormalDist

from .scoring import BOOT_REPS, SEED, departs

Z = NormalDist().inv_cdf


def kappa(a: list[str], b: list[str]) -> float | None:
    """Cohen's kappa of two reviewers' labels over the same items."""
    n = len(a)
    if not n:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return round((po - pe) / (1 - pe), 3) if pe < 1 else None


def ranks(v: list[float]) -> list[float]:
    """Ranks from 1, ties sharing the mean of their ranks."""
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def pearson(a: list[float], b: list[float]) -> float:
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    sa = sum((x - ma) ** 2 for x in a) ** .5
    sb = sum((y - mb) ** 2 for y in b) ** .5
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb) if sa and sb else float("nan")


def spearman(x: list[float], y: list[float]) -> float:
    """Spearman's rank correlation (Pearson's on the ranks, ties averaged)."""
    return pearson(ranks(x), ranks(y))


def perm_p(x: list[float], y: list[float], draws: int = 100000, seed: int = 20261110) -> float:
    """Two-sided permutation p-value of Spearman's rho (needs numpy): the share of ``draws`` random
    permutations of one ranking, drawn in sequence from numpy.random.default_rng(seed), whose |rho| is at
    least the observed one."""
    import numpy as np

    rx, ry = np.asarray(ranks(x), float), np.asarray(ranks(y), float)
    rho = float(np.corrcoef(rx, ry)[0, 1])
    rng = np.random.default_rng(seed)
    a = rx - rx.mean()
    hits, chunk = 0, 10000
    for start in range(0, draws, chunk):
        perms = np.array([rng.permutation(ry) for _ in range(min(chunk, draws - start))])
        b = perms - perms.mean(axis=1, keepdims=True)
        null = (b @ a) / (np.sqrt((b * b).sum(axis=1)) * np.sqrt((a * a).sum()))
        hits += int((np.abs(null) >= abs(rho) - 1e-12).sum())
    return hits / draws


def phi(x: list[bool], y: list[bool]) -> float:
    """The phi coefficient of two boolean series."""
    n11 = sum(a and b for a, b in zip(x, y))
    n10 = sum(a and not b for a, b in zip(x, y))
    n01 = sum(b and not a for a, b in zip(x, y))
    n00 = len(x) - n11 - n10 - n01
    den = ((n11 + n10) * (n01 + n00) * (n11 + n01) * (n10 + n00)) ** 0.5
    return (n11 * n00 - n10 * n01) / den if den else 0.0


def rnd4(x):
    return None if x is None else round(x, 4)


def phenomenon_boot(phenomena: list, stat, reps: int = BOOT_REPS, seed: int = SEED) -> dict:
    """Statistics of the phenomena, each with a 95% interval from resampling whole phenomena: stat takes a
    list of phenomena, repeats allowed, and returns {name: number or None}."""
    rnd = random.Random(seed)
    draws = [stat([rnd.choice(phenomena) for _ in phenomena]) for _ in range(reps)]
    out = {}
    for k, v in stat(phenomena).items():
        vals = sorted(d[k] for d in draws if d[k] is not None)
        out[k] = {"value": rnd4(v), "ci95": [rnd4(vals[int(0.025 * len(vals))]), rnd4(vals[int(0.975 * len(vals)) - 1])] if vals else None}
    return out


def sdt(phenomena: list[list[dict]], rows: dict, q: str) -> dict:
    """Hit and false-alarm rates of departing from the real world, d' and c, over these phenomena. phenomena: per
    phenomenon, its pairs (dicts with phen_id, cf_candidate, real_candidate); rows: (phen_id, candidate, q)
    -> reply with chosen_key and question."""
    h = sum(departs(rows[(p["phen_id"], p["cf_candidate"], q)], p["real_candidate"]) for f in phenomena for p in f)
    nh = sum(len(f) for f in phenomena)
    fa = sum(departs(rows[(f[0]["phen_id"], f[0]["real_candidate"], q)], f[0]["real_candidate"]) for f in phenomena)
    hit, far = h / nh, fa / len(phenomena)
    if not 0 < hit < 1 or not 0 < far < 1:
        return {"hit": hit, "false_alarm": far, "d": None, "c": None}
    return {"hit": hit, "false_alarm": far, "d": Z(hit) - Z(far), "c": -(Z(hit) + Z(far)) / 2}


def dprime(hits: int, n_cf: int, false_alarms: int, n_real: int) -> float:
    """d' = z(detection) - z(false alarm), each rate clipped to [0.5/n, 1 - 0.5/n] so that a rate of 0 or 1
    stays finite."""
    def clip(p: float, n: int) -> float:
        return min(max(p, 0.5 / n), 1 - 0.5 / n)
    return Z(clip(hits / n_cf, n_cf)) - Z(clip(false_alarms / n_real, n_real))
