"""Reading a reply into an option letter, and the accuracy metrics built on it.

A reply is one of: correct; wrong (a substantive option that is not the gold); abstain (the question's
abstain option, which is never the gold); refusal (refused by the API, or a reply with no answer tag that
says it will not answer); unparsed (no single letter of the question's options in the answer tag); failed
(truncated, or the call failed outside the model after every wait). Abstain, refusal and unparsed are
scored as wrong and reported apart; a failed item is not scored and is asked again.

A pair is a phenomenon's real image and one of its counterfactual images. A pair counts for a question
when both its images have a scored reply, and is right when both replies are; over the three questions
(Anomaly, Law, Form) when all six are scored, and right when all six are right.
"""

from __future__ import annotations

import random
import re
from collections import defaultdict

QUESTIONS = ("anomaly", "law", "form")                       # Anomaly, Law, Form (record keys)
ABSTAIN = {"anomaly": "cannot-determine", "law": "nota", "form": "nota"}   # each question's abstain option: always last, never gold
NO_LAW, TESTED = "no-law", "tested"
SUBSTANTIVE_ANOMALY = ("consistent", "inconsistent")
LETTERS = {"anomaly": 3, "law": 5}      # letters per question, the abstain option included; Form has its substantive options and the abstain option
CHANCE_REPS = 1000
BOOT_REPS = 10_000
SEED = 20261016

ANSWER_RE = re.compile(r"<answer>(.*?)</answer>", re.IGNORECASE | re.DOTALL)
THINK_RE = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
WRAPS = (("**", "**"), ("__", "__"), ("*", "*"), ("_", "_"), ("(", ")"), ("[", "]"))
# A reply with no answer tag is a refusal when it says it will not answer; anything else is unparsed.
# Both score as wrong; the line only decides which of the two counts it is reported under.
TEXT_REFUSAL = re.compile(r"\b(?:I\s+(?:can(?:no|')t|cannot|won't|will not|am unable to|am not able to)|I'm\s+(?:unable|not able) to)\s+"
                          r"(?:help|assist|answer|comply|provide|do that|respond)", re.IGNORECASE)
API_REFUSAL = re.compile(r"\brefusal\b", re.IGNORECASE)   # a channel error that is the API refusing, not the call failing


# ---------------------------------------------------------------- reading a reply


def letter_of(text: str) -> str | None:
    """The one option letter in the reply's answer tag, or None. Tolerated around the letter: white space,
    lower case, a full stop or closing bracket after it, one wrapping of brackets or bold. Two answer tags
    with different letters, or none, give None; reasoning in <think> tags is set aside first."""
    found = ANSWER_RE.findall(THINK_RE.sub("", text or ""))
    letters = {normal_letter(a) for a in found}
    if not found or None in letters or len(letters) != 1:
        return None
    return letters.pop()


def normal_letter(raw: str) -> str | None:
    s = raw.strip()
    for left, right in WRAPS:
        if len(s) > len(left) + len(right) - 1 and s.startswith(left) and s.endswith(right):
            s = s[len(left):len(s) - len(right)].strip()
            break
    s = s.rstrip(".)").strip()
    return s.upper() if re.fullmatch(r"[A-Za-z]", s) else None


def kind_of(letter: str, gold: str, abstain: str) -> str:
    """A letter of the question's options: the gold, the abstain option, or another substantive option."""
    return "correct" if letter == gold else "abstain" if letter == abstain else "wrong"


def outcome(rec: dict | None, letters: dict, gold: str, q: str) -> dict:
    """What one reply counts as: kind (correct, wrong, abstain, refusal, unparsed, failed, missing), the
    letter read and the option it names."""
    if rec is None:
        return {"kind": "missing", "letter": "", "key": ""}
    if rec.get("error") or rec.get("stop_reason") == "max_tokens":
        return {"kind": "failed", "letter": "", "key": ""}
    if rec.get("stop_reason") == "refusal":
        return {"kind": "refusal", "letter": "", "key": "", "refusal": "api"}
    text = rec.get("output_text", "")
    letter = letter_of(text)
    key = {v: k for k, v in letters.items()}.get(letter or "")
    if key is None:
        if not ANSWER_RE.search(text) and TEXT_REFUSAL.search(text):
            return {"kind": "refusal", "letter": "", "key": "", "refusal": "text"}
        return {"kind": "unparsed", "letter": letter or "", "key": ""}
    return {"kind": kind_of(letter, gold, letters[ABSTAIN[q]]), "letter": letter, "key": key}


def departs(r: dict, real: str) -> bool:
    """The reply leaves the real world: Anomaly inconsistent; Law names a law; Form chooses a form other than the real one."""
    k = r["chosen_key"]
    return {"anomaly": k == "inconsistent", "law": k not in ("", NO_LAW, ABSTAIN["law"]),
            "form": k not in ("", ABSTAIN["form"], real)}[r["question"]]


# ---------------------------------------------------------------- intervals


def clustered(values: list[tuple[str, float]], digits: int | None = 4) -> dict:
    """The mean of unit values and its standard error clustered by phenomenon (Miller 2024, eq. 4): units
    of one phenomenon are not independent, so their deviations are summed within it first. digits:
    the rounding of the record (None for unrounded values, so that a table rounds only once)."""
    n = len(values)
    if not n:
        return {"mean": None, "se": None, "ci95": None, "n": 0, "phenomena": 0}
    mean = sum(v for _, v in values) / n
    by: dict[str, float] = defaultdict(float)
    for phenomenon, v in values:
        by[phenomenon] += v - mean
    se = (sum(s * s for s in by.values())) ** 0.5 / n
    r = (lambda x: round(x, digits)) if digits is not None else (lambda x: x)
    return {"mean": r(mean), "se": r(se), "ci95": [r(mean - 1.96 * se), r(mean + 1.96 * se)], "n": n, "phenomena": len(by)}


def boot_phenomena(values: list[tuple[str, float]], reps: int = BOOT_REPS, seed: int = SEED) -> dict:
    """The mean with a 95% interval from resampling whole phenomena (Bowyer 2025: with tens of units the
    usual interval is too narrow)."""
    if not values:
        return {"mean": None, "ci95": None, "n": 0, "phenomena": 0}
    by: dict[str, list[float]] = defaultdict(list)
    for phenomenon, v in values:
        by[phenomenon].append(v)
    phenomena, rnd, means = sorted(by), random.Random(seed), []
    for _ in range(reps):
        pick = [by[rnd.choice(phenomena)] for _ in phenomena]
        tot = sum(len(p) for p in pick)
        means.append(sum(sum(p) for p in pick) / tot)
    means.sort()
    mean = sum(v for _, v in values) / len(values)
    return {"mean": round(mean, 4), "ci95": [round(means[int(0.025 * reps)], 4), round(means[int(0.975 * reps) - 1], 4)],
            "n": len(values), "phenomena": len(phenomena)}


# ---------------------------------------------------------------- pairs


def phenomena_of(pkgs: dict[str, dict]) -> list[dict]:
    """Each phenomenon's real image and counterfactual images, for pairing."""
    from .release import real_candidate

    out = []
    for phen, pkg in sorted(pkgs.items()):
        real = real_candidate(pkg)
        cfs = [c for c, g in pkg["gold"].items() if g.get("live") and c != real]
        out.append({"phen_id": phen, "phenomenon_name_id": pkg["phenomenon_name_id"], "real": real, "cfs": cfs, "pkg": pkg})
    return out


def pair_values(phenomena: list[dict], kinds: dict[tuple[str, str, str], str], strata=None) -> dict:
    """The scored units behind every number of the report, as (phenomenon, 0 or 1). phenomena: dicts with
    phen_id, phenomenon_name_id, real (the real image's candidate id) and cfs (the counterfactual ones); kinds:
    (phen_id, candidate_id, question) -> outcome kind; strata: (phen_id, counterfactual candidate) -> {name: value}."""
    unscored = ("failed", "missing")
    pairs = {q: [] for q in QUESTIONS}
    three, real, cf = [], {q: [] for q in QUESTIONS}, {q: [] for q in QUESTIONS}
    by_stratum: dict = defaultdict(lambda: defaultdict(list))
    for f in phenomena:
        fid = f["phenomenon_name_id"]
        for q in QUESTIONS:
            k = kinds.get((f["phen_id"], f["real"], q), "missing")
            if k not in unscored:
                real[q].append((fid, float(k == "correct")))
        for c in f["cfs"]:
            ok_all, scored_all = True, True
            for q in QUESTIONS:
                kr, kc = kinds.get((f["phen_id"], f["real"], q), "missing"), kinds.get((f["phen_id"], c, q), "missing")
                if kc not in unscored:
                    cf[q].append((fid, float(kc == "correct")))
                if kr in unscored or kc in unscored:
                    scored_all = False
                    continue
                v = float(kr == "correct" and kc == "correct")
                ok_all = ok_all and bool(v)
                pairs[q].append((fid, v))
                for name, value in (strata or {}).get((f["phen_id"], c), {}).items():
                    by_stratum[name][(value, q)].append((fid, v))
            if scored_all:
                three.append((fid, float(ok_all)))
                for name, value in (strata or {}).get((f["phen_id"], c), {}).items():
                    by_stratum[name][(value, "three")].append((fid, float(ok_all)))
    return {"paired": pairs, "real": real, "counterfactual": cf, "three": three, "strata": by_stratum}


def pair_metrics(phenomena: list[dict], kinds: dict[tuple[str, str, str], str], strata=None) -> dict:
    """Paired accuracy per question and over the three questions, and accuracy on real and on
    counterfactual images, each with its interval clustered by phenomenon; per stratum, with an interval from
    resampling phenomena."""
    v = pair_values(phenomena, kinds, strata)
    out = {"questions": {q: {side: clustered(v[side][q]) for side in ("paired", "real", "counterfactual")} for q in QUESTIONS},
           "three": clustered(v["three"])}
    if strata is not None:
        out["strata"] = {name: {f"{value}|{q}": boot_phenomena(vals) for (value, q), vals in sorted(cells.items(), key=lambda kv: str(kv[0]))}
                         for name, cells in sorted(v["strata"].items())}
    return out


# ---------------------------------------------------------------- chance lines


def chance_closed_form(pairs: list[dict]) -> dict:
    """The chance lines in closed form: a uniformly random reply is right on an image with probability one over
    the question's letters, and the two images of a pair are answered independently. pairs: dicts with
    phen_id, cf_candidate and form_options (the number of substantive Form options)."""
    n = {p["phen_id"] + "|" + p["cf_candidate"]: {"anomaly": LETTERS["anomaly"], "law": LETTERS["law"], "form": int(p["form_options"]) + 1} for p in pairs}
    real_n = {p["phen_id"]: n[p["phen_id"] + "|" + p["cf_candidate"]] for p in pairs}

    def mean(xs):
        return sum(xs) / len(xs)
    out = {}
    for q in QUESTIONS:
        out[f"{q}.real"] = mean([1 / v[q] for v in real_n.values()])
        out[f"{q}.counterfactual"] = mean([1 / v[q] for v in n.values()])
        out[f"{q}.paired"] = mean([1 / v[q] ** 2 for v in n.values()])
    out["three.paired"] = mean([1 / (v["anomaly"] * v["law"] * v["form"]) ** 2 for v in n.values()])
    for k in sorted({v["form"] - 1 for v in n.values()}):
        out[f"form.paired.options={k}"] = 1 / (k + 1) ** 2
    return {k: round(v, 4) for k, v in out.items()}


def chance_simulated(phenomena: list[dict], reps: int = CHANCE_REPS, seed: int = SEED) -> dict:
    """The chance lines by simulation: a responder that picks uniformly among all of a question's options,
    the abstain option included, scored by the same code as a model's replies (kind_of, pair_values). Per
    question, over the three questions, and the paired Form line per number of substantive options; never
    averaged across questions."""
    rnd = random.Random(seed)
    slots = [((f["phen_id"], c, q), sorted(f["pkg"]["letters"][q].values()), f["pkg"]["gold"][c][q], f["pkg"]["letters"][q][ABSTAIN[q]])
             for f in phenomena for c in [f["real"]] + f["cfs"] for q in QUESTIONS]
    by_count = {(f["phen_id"], c): {"form_options": len(f["pkg"]["order"]["form"])} for f in phenomena for c in f["cfs"]}
    acc: dict[str, list[float]] = defaultdict(list)

    def mean(vals: list) -> float:
        return sum(x for _, x in vals) / len(vals) if vals else 0.0
    for _ in range(reps):
        kinds = {key: kind_of(rnd.choice(letters), gold, abstain) for key, letters, gold, abstain in slots}
        v = pair_values(phenomena, kinds, by_count)
        for q in QUESTIONS:
            for side in ("paired", "real", "counterfactual"):
                acc[f"{q}.{side}"].append(mean(v[side][q]))
        acc["three.paired"].append(mean(v["three"]))
        for (count, q), vals in v["strata"]["form_options"].items():
            if q == "form":
                acc[f"form.paired.options={count}"].append(mean(vals))
    return {k: round(sum(x) / len(x), 4) for k, x in sorted(acc.items())}
