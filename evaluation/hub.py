"""Evaluate a model on the released dataset as it is hosted on the Hugging Face Hub.

Each row of the dataset is one image with the full text of its three questions and their correct letters. A run asks
every question of every image in a fresh call, the image first and the question's text after it in one user message,
with no system prompt, exactly as the main setting of the paper; the records take the paper's layout,
<root>/records/main/<model>/<question>/<image_id>.json, so a unit with a reply on record is not asked again. Scoring
reads each reply into an option letter and pairs the real image of a phenomenon with each of its counterfactual
images: a pair is right on a question when both images are, and right on all three when all six replies are.

The image sent is the JPEG of the row, byte for byte, after its SHA-256 is checked against the row's `image_sha256`.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cosmos import scoring
from cosmos.io import read_json_or_none, sha256_bytes, sha256_text, write_json
from cosmos.scoring import QUESTIONS

from . import models as M
from .run import ask_with, needs_call, record_path, truncated

DATASET = "Yuhongshi/COSMOS"
SETTING = "main"
SIDES = ("real", "counterfactual", "paired")


def load_rows(dataset: str = DATASET, split: str = "test") -> list[dict]:
    """The rows of the dataset, a Hub id or a local copy of its repository, with each image as its stored bytes."""
    try:
        from datasets import Image, load_dataset
    except ImportError:
        raise SystemExit("reading the dataset needs the datasets package: pip install datasets") from None
    ds = load_dataset(dataset, split=split).cast_column("image", Image(decode=False))
    return list(ds)


def split_id(image_id: str) -> tuple[str, str]:
    """An image id is the phenomenon's name id and the image's candidate id: rainbow-f196c183-c2 -> (rainbow-f196c183, c2)."""
    name_id, cid = image_id.rsplit("-", 1)
    return name_id, cid


def image_file(root: Path, row: dict) -> Path:
    """The row's JPEG under <root>/images/, written once, after its bytes are checked against the row's hash."""
    path = root / "images" / f"{row['image_id']}.jpg"
    if not path.exists():
        blob = row["image"]["bytes"]
        if sha256_bytes(blob) != row["image_sha256"]:
            raise SystemExit(f"{row['image_id']}: the image's bytes do not match its image_sha256")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    return path


def units_of(rows: list[dict], question: str) -> list[dict]:
    """One unit per image for a question: the text of the row's question, sent with the row's image."""
    out = []
    for row in rows:
        name_id, cid = split_id(row["image_id"])
        text = row[f"{question}_question"]
        out.append({"unit_id": row["image_id"], "phen_id": row["phenomenon_id"], "phenomenon_name_id": name_id,
                    "question": question, "candidate_id": cid, "text": text, "text_sha256": sha256_text(text),
                    "image": {"sha256": row["image_sha256"]}, "row": row})
    return out


def cmd_run(rows: list[dict], root: Path, model: str, dataset: str = DATASET, channel: str = "", retry: bool = False,
            limit: int = 0, workers: int = 4) -> dict:
    """Ask a model every question of every image of the rows; with retry, ask again the units that failed or were
    cut off at the cap, with twice the cap."""
    if model not in M.MODELS:
        raise SystemExit(f"unknown model {model}; one of {', '.join(M.MODELS)}")
    channel_used, _ = M.endpoint(model, channel)
    root.mkdir(parents=True, exist_ok=True)
    out = {"asked": 0, "failed": 0}
    for q in QUESTIONS:
        units = units_of(rows, q)
        run = {"setting": SETTING, "cell": q, "model": model, "channel": channel_used, "manifest_sha256": ""}
        todo = [u for u in units if needs_call(read_json_or_none(record_path(root, SETTING, model, q, u["unit_id"])), retry)]
        todo = todo[:limit] if limit else todo
        paths = {u["unit_id"]: image_file(root, u["row"]) for u in todo}   # written once, before the calls run side by side
        max_output = M.MODELS[model]["cap"] * (2 if retry else 1)
        label = f"{SETTING}/{q}/{model}"
        print(f"{label}: {len(units)} units, {len(todo)} to ask", flush=True)

        def ask(u: dict) -> dict:
            unit = {k: v for k, v in u.items() if k != "row"}
            return ask_with(root, run, unit, [paths[u["unit_id"]]], {}, max_output, {"dataset": dataset})

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            recs = list(pool.map(ask, todo))
        failed = sum(1 for r in recs if r.get("error") or truncated(r))
        print(f"{label}: asked {len(recs)}, {failed} failed or truncated", flush=True)
        out["asked"] += len(recs)
        out["failed"] += failed
    return out


def kind_of(rec: dict | None, gold: str) -> str:
    """What a reply counts as: correct; wrong (another letter); unparsed (no single letter in the answer tag); refusal
    (refused by the API, or a reply with no answer tag that says it will not answer); failed (the call failed or the
    reply was cut off), which is not scored; missing (no record). Wrong, unparsed and refusal all score as wrong."""
    if rec is None:
        return "missing"
    if rec.get("error") or rec.get("stop_reason") == "max_tokens":
        return "failed"
    if rec.get("stop_reason") == "refusal":
        return "refusal"
    text = rec.get("output_text", "")
    letter = scoring.letter_of(text)
    if letter is None:
        return "refusal" if not scoring.ANSWER_RE.search(text) and scoring.TEXT_REFUSAL.search(text) else "unparsed"
    return "correct" if letter == gold else "wrong"


def phenomena_of(rows: list[dict]) -> list[dict]:
    """Each phenomenon's real image and counterfactual images, by candidate id, for pairing."""
    by: dict[str, dict] = defaultdict(lambda: {"real": "", "cfs": []})
    for row in rows:
        name_id, cid = split_id(row["image_id"])
        f = by[row["phenomenon_id"]]
        f.update(phen_id=row["phenomenon_id"], phenomenon_name_id=name_id)
        if row["image_role"] == "real":
            f["real"] = cid
        else:
            f["cfs"].append(cid)
    return [by[p] for p in sorted(by)]


def score(rows: list[dict], root: Path, model: str) -> dict:
    """Accuracy on real images, on counterfactual images and on pairs for each question, and on pairs over all three."""
    kinds = {}
    for row in rows:
        _, cid = split_id(row["image_id"])
        for q in QUESTIONS:
            rec = read_json_or_none(record_path(root, SETTING, model, q, row["image_id"]))
            kinds[(row["phenomenon_id"], cid, q)] = kind_of(rec, row[f"{q}_answer"])
    phenomena = phenomena_of(rows)
    v = scoring.pair_values(phenomena, kinds)
    report = {"model": model, "phenomena": len(phenomena), "images": len(rows), "pairs": sum(len(f["cfs"]) for f in phenomena),
              "questions": {}}
    for q in QUESTIONS:
        c = {side: [int(sum(x for _, x in v[side][q])), len(v[side][q])] for side in SIDES}
        c["failures"] = dict(sorted(Counter(k for (_, _, qq), k in kinds.items() if qq == q and k not in ("correct", "wrong")).items()))
        report["questions"][q] = c
    report["all"] = [int(sum(x for _, x in v["three"])), len(v["three"])]
    report["metrics"] = scoring.pair_metrics(phenomena, kinds)
    return report


def pct(k_n: list[int]) -> str:
    k, n = k_n
    return f"{100 * k / n:5.1f}% ({k}/{n})" if n else "   n/a"


def cmd_score(rows: list[dict], root: Path, model: str, out: Path | None = None) -> dict:
    """Score a model's records and print one line per question and one over all three; write the report to out."""
    report = score(rows, root, model)
    if out:
        write_json(out, report)
    print(f"{model}: {report['phenomena']} phenomena, {report['images']} images, {report['pairs']} pairs")
    for q, c in report["questions"].items():
        failures = ", ".join(f"{k} {n}" for k, n in c["failures"].items())
        print(f"  {q:<8} real {pct(c['real'])}  counterfactual {pct(c['counterfactual'])}  both {pct(c['paired'])}"
              + (f"  [{failures}]" if failures else ""))
    print(f"  all three on both images {pct(report['all'])}")
    return report
