"""The run and the scoring on the dataset's rows (as the Hub serves them), offline: the rows are built from a stored
phenomenon's package, and the scoring is checked against the paper's scoring of the same records."""

import io
import json
from pathlib import Path

import pytest
from PIL import Image

from cosmos import providers
from cosmos.io import sha256_bytes, write_json
from cosmos.paths import F_PHENOMENON
from cosmos.scoring import QUESTIONS
from evaluation import hub as H
from evaluation import score as S
from evaluation import units as U

GOLDEN = Path(__file__).parent / "golden" / "eval"
MODEL = "claude-opus-5-5"


def jpeg(shade: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (shade, 90, 30)).save(buf, "JPEG", quality=95)
    return buf.getvalue()


@pytest.fixture
def halo(tmp_path, monkeypatch):
    """The halo phenomenon as dataset rows (one per live image, real image first) and as the package they come from."""
    pkg = json.loads((GOLDEN / "halo.json").read_text(encoding="utf-8"))["package"]
    real = U.real_candidate(pkg)
    live = sorted((c for c, g in pkg["gold"].items() if g.get("live")), key=lambda c: (c != real, c))
    rows = []
    for i, cid in enumerate(live):
        blob = jpeg(10 + 40 * i)
        rows.append({"image_id": f"{pkg['phenomenon_name_id']}-{cid}", "phenomenon_id": pkg["phen_id"],
                     "image_role": "real" if cid == real else "counterfactual", "image": {"bytes": blob, "path": f"{cid}.jpg"},
                     "image_sha256": sha256_bytes(blob),
                     **{f"{q}_question": pkg["text"][q] for q in QUESTIONS}, **{f"{q}_answer": pkg["gold"][cid][q] for q in QUESTIONS}})
    monkeypatch.setattr("cosmos.ask.TRANSPORT_WAITS", ())
    return {"pkg": pkg, "rows": rows, "root": tmp_path / "runs", "packages": tmp_path / "packages"}


def reply(letter: str) -> str:
    return f"<response><answer>{letter}</answer><explanation>Because.</explanation></response>"


@pytest.fixture
def model(monkeypatch, halo):
    """A fake model on the Anthropic channel that answers from a table of (image file, question) -> reply text."""
    by_text = {halo["pkg"]["text"][q]: q for q in QUESTIONS}
    state = {"sent": [], "replies": {}}

    def call(system, user, images, model="", effort="", **kw):
        name = Path(images[0]).name
        state["sent"].append({"system": system, "user": user, "image": name, "bytes": Path(images[0]).read_bytes()})
        return {"text": state["replies"].get((name, by_text[user]), reply("A")), "model_actual": model, "response_id": "r",
                "usage": {}, "stop_reason": "end_turn"}

    monkeypatch.setitem(providers.CHANNELS, "anthropic", call)
    return state


def test_a_run_asks_every_question_of_every_image_once_with_the_rows_image_and_text(halo, model):
    rows, root = halo["rows"], halo["root"]
    out = H.cmd_run(rows, root, MODEL)
    assert out == {"asked": 3 * len(rows), "failed": 0}
    by_id = {r["image_id"]: r for r in rows}
    for sent in model["sent"]:
        row = by_id[sent["image"].removesuffix(".jpg")]
        assert sent["system"] == "" and sent["bytes"] == row["image"]["bytes"]
        assert sent["user"] in (row["anomaly_question"], row["law_question"], row["form_question"])
    rec = json.loads((root / "records" / "main" / MODEL / "form" / f"{rows[1]['image_id']}.json").read_text(encoding="utf-8"))
    assert rec["user_text"] == rows[1]["form_question"] and rec["candidate_id"] == rows[1]["image_id"].rsplit("-", 1)[1]
    assert H.cmd_run(rows, root, MODEL) == {"asked": 0, "failed": 0}        # a unit with a reply is not asked again


def test_an_image_whose_bytes_do_not_match_its_hash_is_not_sent(halo, model):
    halo["rows"][0]["image_sha256"] = "0" * 64
    with pytest.raises(SystemExit, match="image_sha256"):
        H.cmd_run(halo["rows"], halo["root"], MODEL)
    assert model["sent"] == []


def test_the_scoring_of_the_rows_agrees_with_the_papers_scoring_of_the_same_records(halo, model):
    rows, pkg = halo["rows"], halo["pkg"]
    # right, wrong, unparsed and refused replies spread over the images and questions
    letters = "ABCDE"
    for i, row in enumerate(rows):
        for j, q in enumerate(QUESTIONS):
            gold = row[f"{q}_answer"]
            text = (reply(gold) if (i + j) % 3 else reply(next(x for x in letters if x != gold)) if (i + j) % 2 else "I can't help with that.")
            model["replies"][(f"{row['image_id']}.jpg", q)] = text
    model["replies"][(f"{rows[0]['image_id']}.jpg", "law")] = "no tag here"
    H.cmd_run(rows, halo["root"], MODEL)
    write_json(halo["packages"] / pkg["phen_id"] / F_PHENOMENON, pkg)

    mine = H.score(rows, halo["root"], MODEL)
    paper = S.score_setting(S.load_packages_dir(halo["packages"]), halo["root"] / "records", "main", MODEL)
    for q in QUESTIONS:
        for side in H.SIDES:
            assert mine["questions"][q][side] == paper["cells"][q][side], (q, side)
    assert mine["all"] == paper["all"]
    assert mine["metrics"] == paper["metrics"]
    assert 0 < mine["all"][1] and mine["pairs"] == len(rows) - 1
