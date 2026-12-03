"""The check, the run (with a fake model) and the scoring, offline, on a stored phenomenon's package."""

import json
from pathlib import Path

import pytest
from PIL import Image

from cosmos import providers
from cosmos.errors import TransportError
from cosmos.io import read_json, sha256_file, write_json
from cosmos.paths import F_PHENOMENON, F_SCENE, Workspace
from cosmos.release import rows_sha256
from cosmos.scoring import outcome
from evaluation import run as R
from evaluation import score as S
from evaluation import units as U
from evaluation.settings import cells as C

GOLDEN = Path(__file__).parent / "golden" / "eval"


def reply(letter: str) -> str:
    return f"<response><answer>{letter}</answer><explanation>Because.</explanation></response>"


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A workspace holding the halo phenomenon (its package, scene card and tiny images), a release list over it, and an
    evaluation folder."""
    g = json.loads((GOLDEN / "halo.json").read_text(encoding="utf-8"))
    pkg, w = g["package"], Workspace(tmp_path / "ws")
    files = sorted({it["image"]["file"] for it in pkg["items"]})
    for it in pkg["items"]:
        path = w.root / it["image"]["file"]
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (64, 48), (10 + 20 * files.index(it["image"]["file"]), 90, 30)).save(path)
        it["image"]["sha256"] = sha256_file(path)
    write_json(w.question_runs / pkg["phen_id"] / F_PHENOMENON, pkg)
    write_json(w.run(pkg["phen_id"]) / F_SCENE, g["card"])
    row = {"phen_id": pkg["phen_id"], "phenomenon_name_id": pkg["phenomenon_name_id"], "package_sha256": sha256_file(w.question_runs / pkg["phen_id"] / F_PHENOMENON),
           "verdict": "ok", "decided": "x"}
    manifest = w.release_dir / "batch-1.json"
    write_json(manifest, {"batch": 1, "generated": "x", "sha256": rows_sha256([row]), "phenomena": [row]})
    root = tmp_path / "eval"
    root.mkdir()
    monkeypatch.setattr("cosmos.ask.TRANSPORT_WAITS", ())
    return {"ws": w.root, "pkg": pkg, "manifest": manifest, "root": root, "row": row, "g": g}


@pytest.fixture
def model(monkeypatch):
    """A fake model on the Anthropic channel: policy(pkg, text) -> reply text; every call is kept."""
    state = {"sent": [], "policy": None, "fail": 0}

    def call(system, user, images, model="", effort="", **kw):
        state["sent"].append({"system": system, "user": user, "images": [Path(i).name for i in images], "model": model, "effort": effort, **kw})
        if state["fail"]:
            state["fail"] -= 1
            raise TransportError("connection reset")
        return {"text": state["policy"](user), "model_actual": model, "response_id": "r", "usage": {}, "stop_reason": "end_turn"}

    monkeypatch.setitem(providers.CHANNELS, "anthropic", call)
    return state


def gold_policy(pkg):
    by_text = {pkg["text"][q]: q for q in ("anomaly", "law", "form")}
    items = {(it["question"], it["image"]["sha256"][:16]): it for it in pkg["items"]}
    box = {}

    def policy(user):
        q = by_text[user]
        return reply(box.get("letter") or next(it["gold"] for it in pkg["items"] if it["question"] == q))
    return policy


# ---------------------------------------------------------------- the check


def test_the_check_passes_the_package_and_catches_a_changed_image_text_or_list(world):
    ws, manifest, root = world["ws"], world["manifest"], world["root"]
    rec = U.cmd_check(ws, root, manifest)
    assert rec["passed"] == [world["pkg"]["phen_id"]] and not rec["phenomena"][0]["problems"]
    assert U.check_file(ws, root, manifest) == root / "checks" / "batch-1.json" and (root / "checks" / "batch-1.json").exists()
    img = ws / world["pkg"]["items"][0]["image"]["file"]
    Image.new("RGB", (64, 48), (1, 2, 3)).save(img)
    rec = U.cmd_check(ws, root, manifest)
    assert rec["passed"] == [] and any("image" in p for p in rec["phenomena"][0]["problems"])
    data = read_json(manifest)
    data["phenomena"][0]["verdict"] = "redraw"                      # a row changed after the header's hash was computed
    write_json(manifest, data)
    assert U.cmd_check(ws, root, manifest)["passed"] == []


def test_the_check_catches_a_space_in_the_text_even_when_every_hash_agrees(world):
    ws, manifest, root, pkg = world["ws"], world["manifest"], world["root"], world["pkg"]
    f = Workspace(ws).question_runs / pkg["phen_id"] / F_PHENOMENON
    changed = read_json(f)
    changed["text"]["anomaly"] = changed["text"]["anomaly"].replace("Question:", "Question: ", 1)
    changed["text"]["sha256"]["anomaly"] = U.sha256_text(changed["text"]["anomaly"])
    write_json(f, changed)
    row = {**world["row"], "package_sha256": sha256_file(f)}
    write_json(manifest, {"batch": 1, "generated": "x", "sha256": rows_sha256([row]), "phenomena": [row]})
    rec = U.cmd_check(ws, root, manifest)
    assert rec["passed"] == [] and any("frozen Anomaly text" in p for p in rec["phenomena"][0]["problems"])


def test_an_earlier_package_kept_under_attempts_is_found_by_its_hash(world):
    ws, manifest, root, pkg = world["ws"], world["manifest"], world["root"], world["pkg"]
    d = Workspace(ws).question_runs / pkg["phen_id"]
    (d / "attempts" / "1").mkdir(parents=True)
    (d / "attempts" / "1" / F_PHENOMENON).write_bytes((d / F_PHENOMENON).read_bytes())
    (d / F_PHENOMENON).write_text("{}", encoding="utf-8")                      # built again since, as another package
    rec = U.cmd_check(ws, root, manifest)
    assert rec["passed"] == [pkg["phen_id"]] and rec["phenomena"][0]["package_file"].endswith("attempts/1/07-phenomenon.json")


# ---------------------------------------------------------------- the run


def test_a_run_asks_each_image_once_with_the_image_first_and_no_system_prompt(world, model):
    ws, manifest, root, pkg = world["ws"], world["manifest"], world["root"], world["pkg"]
    U.cmd_check(ws, root, manifest)
    model["policy"] = gold_policy(pkg)
    out = R.cmd_run(ws, root, manifest, "claude-opus-5-5", "main", "anomaly")
    live = [c for c, g in pkg["gold"].items() if g.get("live")]
    assert out == {"asked": len(live), "failed": 0} and len(model["sent"]) == len(live)
    assert all(s["system"] == "" and len(s["images"]) == 1 and s["user"] == pkg["text"]["anomaly"] and s["model"] == "claude-opus-5-5"
               and s["effort"] == "high" and s["max_tokens"] == 32000 for s in model["sent"])
    rec = read_json(R.record_path(root, "main", "claude-opus-5-5", "anomaly", f"{pkg['phenomenon_name_id']}-{live[0]}"))
    assert rec["user_text"] == pkg["text"]["anomaly"] and rec["text_sha256"] == U.sha256_text(pkg["text"]["anomaly"]) and rec["output_text"]
    R.cmd_run(ws, root, manifest, "claude-opus-5-5", "main", "anomaly")        # a unit with a reply is not asked again
    assert len(model["sent"]) == len(live)


def test_a_cell_asked_without_the_image_sends_no_image_and_a_failed_call_is_asked_again_on_retry(world, model):
    ws, manifest, root, pkg = world["ws"], world["manifest"], world["root"], world["pkg"]
    U.cmd_check(ws, root, manifest)
    model["policy"] = gold_policy(pkg)
    model["fail"] = 1
    out = R.cmd_run(ws, root, manifest, "claude-opus-5-5", "no-image", "law")
    assert out == {"asked": 1, "failed": 1} and model["sent"][0]["images"] == []
    out = R.cmd_run(ws, root, manifest, "claude-opus-5-5", "no-image", "law", retry=True)
    assert out == {"asked": 1, "failed": 0} and model["sent"][-1]["max_tokens"] == 64000
    rec = read_json(R.record_path(root, "no-image", "claude-opus-5-5", "law", f"{pkg['phenomenon_name_id']}-blind"))
    assert rec["attempt"] == 2 and (R.record_path(root, "no-image", "claude-opus-5-5", "law", f"{pkg['phenomenon_name_id']}-blind").parent / "attempts" / "1").is_dir()


def test_an_api_refusal_is_kept_as_the_models_reply(world, monkeypatch):
    ws, manifest, root, pkg = world["ws"], world["manifest"], world["root"], world["pkg"]
    U.cmd_check(ws, root, manifest)

    def refuse(*a, **k):
        raise TransportError("anthropic 400: the model's reply stopped with a refusal")
    monkeypatch.setitem(providers.CHANNELS, "anthropic", refuse)
    R.cmd_run(ws, root, manifest, "claude-opus-5-5", "no-image", "anomaly")
    rec = read_json(R.record_path(root, "no-image", "claude-opus-5-5", "anomaly", f"{pkg['phenomenon_name_id']}-blind"))
    assert rec["stop_reason"] == "refusal" and not rec["error"]
    assert outcome(rec, pkg["letters"]["anomaly"], "A", "anomaly")["kind"] == "refusal"


# ---------------------------------------------------------------- scoring


def test_scoring_counts_real_counterfactual_and_paired_replies_and_the_three_questions(world, model):
    ws, manifest, root, pkg = world["ws"], world["manifest"], world["root"], world["pkg"]
    packages = root / "packages"
    write_json(packages / pkg["phen_id"] / F_PHENOMENON, pkg)
    U.cmd_check(ws, root, manifest)
    model["policy"] = gold_policy(pkg)
    R.cmd_run(ws, root, manifest, "claude-opus-5-5", "main")
    rep = S.score_setting(S.load_packages_dir(packages), root / "records", "main", "claude-opus-5-5", chance_reps=20)
    n_cf = len([c for c, g in pkg["gold"].items() if g.get("live")]) - 1
    # every question is answered with the gold of its first image, which is right on the images that share it
    assert rep["phenomena"] == 1 and rep["pairs"] == n_cf and set(rep["cells"]) == {"anomaly", "law", "form"}
    assert all(c["complete"] and c["real"][1] == 1 and c["counterfactual"][1] == n_cf for c in rep["cells"].values())
    assert rep["all"][1] == n_cf and set(rep["chance"]) >= {"anomaly.paired", "three.paired"} and "anomaly.paired" in rep["chance_closed_form"]


def test_a_cell_with_a_unit_on_no_record_is_incomplete_and_a_failed_reply_is_not_scored(world):
    pkg = world["pkg"]
    cell = C.get_cell("main", "anomaly")
    real = U.real_candidate(pkg)
    recs = {f"{pkg['phenomenon_name_id']}-{real}": {"output_text": reply(pkg["gold"][real]["anomaly"])}}
    out = S.score_cell({pkg["phen_id"]: pkg}, recs, cell)
    assert out["real"] == [1, 1] and out["counterfactual"][1] == 0 and not out["complete"] and out["missing"] == len(pkg["gold"]) - 1 - 0 or out["missing"] > 0
    cf = next(c for c, g in pkg["gold"].items() if g.get("live") and c != real)
    recs = {f"{pkg['phenomenon_name_id']}-{c}": {"output_text": reply("Z")} for c, g in pkg["gold"].items() if g.get("live")}
    recs[f"{pkg['phenomenon_name_id']}-{cf}"] = {"error": "transport: reset", "output_text": ""}
    out = S.score_cell({pkg["phen_id"]: pkg}, recs, cell)
    assert out["failures"].get("failed") == 1 and out["failures"].get("unparsed", 0) >= 1 and not out["complete"]


def test_replies_are_read_into_one_letter_or_a_failure():
    letters = {"consistent": "A", "inconsistent": "B", "cannot-determine": "C"}
    assert outcome({"output_text": reply("B")}, letters, "B", "anomaly")["kind"] == "correct"
    assert outcome({"output_text": "<answer> b. </answer>"}, letters, "B", "anomaly")["kind"] == "correct"
    assert outcome({"output_text": reply("C")}, letters, "B", "anomaly")["kind"] == "abstain"
    assert outcome({"output_text": "<answer>B</answer><answer>A</answer>"}, letters, "B", "anomaly")["kind"] == "unparsed"
    assert outcome({"output_text": "I can't help with that request."}, letters, "B", "anomaly")["refusal"] == "text"
    assert outcome({"output_text": reply("B"), "stop_reason": "max_tokens"}, letters, "B", "anomaly")["kind"] == "failed"
    assert outcome(None, letters, "B", "anomaly")["kind"] == "missing"
