"""Step c, VLM as judge: every live image of a phenomenon is looked at by a vision-language model
next to the original image, knowing the version's causal chain line and how the picture should look
(prompts/construction/c_generation/prompt05-vlm-as-judge.md): drawn, partly-drawn, not-drawn,
extra-change or question -> 04-blind/<candidate>/judge.json.

The judge sees the whole picture, where the blind reading answers only the questionnaire, so it is
the main check. An image the blind reading doubts, judged before the doubt was known and passed, is
judged again with the questions that raised the doubt. Nothing is removed on this step: the verdicts
go to the author, who decides at the image review.
"""
from __future__ import annotations

import shutil
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cosmos import ask, schema, usage
from cosmos.images import jpeg
from cosmos.io import read_json, read_json_or_none, set_aside, stamp, write_json
from cosmos.paths import F_PHENOMENON, F_SCENE, PROMPTS_ROOT, Workspace
from cosmos.prompts import load_prompt

from .instruction import run_dir

JUDGE_PROMPT = PROMPTS_ROOT / "construction" / "c_generation" / "prompt05-vlm-as-judge.md"
STEP_JUDGE = "judge"
VERDICTS = ("drawn", "partly-drawn", "not-drawn", "extra-change", "question")
FLAG = ("other", "none", "unverifiable")
schema.register(STEP_JUDGE, schema.obj({"verdict": schema.enum(*VERDICTS), "reason": schema.S}))


def blind_dir(ws: Path, phen: str) -> Path:
    return run_dir(ws, phen) / "04-blind"


def phenomena(ws: Path, only: list[str]) -> list[str]:
    """The phenomena whose questions are assembled, and those named explicitly (only these, if named)."""
    out = {f.parent.name for f in sorted(Workspace(ws).question_runs.glob(f"*/{F_PHENOMENON}")) if read_json(f).get("state") == "assembled"}
    return sorted(p for p in out | set(only) if not only or p in only)


def live_images(ws: Path, phen: str) -> list[dict]:
    """Every image the image review accepted, as its record names it; for a review not read back
    yet, every image its form shows."""
    f = run_dir(ws, phen) / "03-review.json"
    if f.exists():
        return [{"cid": v["candidate_id"], "is_real": v["is_real"], "file": v["image"]["file"], "sha256": v["image"]["sha256"]}
                for v in read_json(f)["variants"] if v["state"] == "live"]
    from construction.human_review import image_review
    return [{"cid": v["candidate_id"], "is_real": v["is_real"], "file": v["choices"][0]["file"], "sha256": v["choices"][0]["sha256"]}
            for v in image_review.shown(ws, phen)]


def doubt_lines(row: dict | None) -> str:
    if row is None:
        return "None given: the blind reading of this image has not run."
    if row["class"] not in FLAG:
        return "None: the blind reading confirmed this version."
    return "\n".join(f"{t['question']} | {' / '.join(t['allowed']) or '(none)'} | "
                     + "; ".join(f"reader {i}: {a}" for i, a in enumerate((t['answers'] or {}).values(), 1))
                     for t in row["doubts"]) or f"The readers' facts {row['why']}."


def judge_slots(ws: Path, phen: str, cid: str) -> dict:
    """The judge's slots for one version, all but the doubts: the phenomenon, the version's causal
    chain line, and how the edited picture should look (the real version: the original image as it is)."""
    card = read_json(Workspace(ws).run(phen) / F_SCENE)
    cand = next(c for c in card["candidates"] if c["id"] == cid)
    line = next(v["en"] for v in read_json(run_dir(ws, phen) / "03-causal-chain.json")["payload"]["versions"] if v["id"] == cid)
    look = ("The photograph exactly as it is: nothing changed." if cand["is_real"] else
            "\n".join(f"- {ch['appearance']}" for ch in cand.get("changes") or [] if ch.get("appearance")))
    return {"phenomenon": card["pair"]["phenomenon"], "line": line, "should_look": look or "(no description)"}


def judge_check(p: dict) -> list[str]:
    return [] if p.get("reason", "").strip() else ["reason is empty"]


def render(ws: Path, phen: str, cid: str, row: dict | None = None) -> str:
    """The text the judge is sent for one version (its user message), without a call."""
    return load_prompt(JUDGE_PROMPT).fill(**{**judge_slots(ws, phen, cid), "doubts": doubt_lines(row)})


def judge_image(ws: Path, phen: str, img: dict, row: dict | None) -> str:
    """One judgement of an edited image (its file relative to the phenomenon's image folder) next to the
    original image -> 04-blind/<candidate>/judge.json (an earlier one moves into attempts/)."""
    d = run_dir(ws, phen)
    out = blind_dir(ws, phen) / img["cid"] / "judge.json"
    slots = {**judge_slots(ws, phen, img["cid"]), "doubts": doubt_lines(row)}
    tmp = Path(tempfile.mkdtemp(prefix="cosmos-judge-"))
    try:
        orig = jpeg(d / "working-base.png", tmp / "1.jpg")
        edited = jpeg(d / img["file"], tmp / "2.jpg")
        payload, errors = ask.ask(blind_dir(ws, phen), STEP_JUDGE, JUDGE_PROMPT, slots, [orig, edited], judge_check, original_image=img["cid"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if ask.transport_failed(errors):
        raise RuntimeError(f"{phen}/{img['cid']}: {errors[0][:300]}")
    rec = {"phen_id": phen, "cid": img["cid"], "blind_class": row["class"] if row else "",
           "verdict": "" if errors else payload.get("verdict", ""), "reason": "" if errors else payload.get("reason", ""),
           "check_errors": errors, "prompt_version": load_prompt(JUDGE_PROMPT).version,
           "model": ask.STEP_MODEL.get(STEP_JUDGE, usage.DEFAULT_MODEL), "image_sha256": img["sha256"], "written": stamp()}
    out.parent.mkdir(parents=True, exist_ok=True)
    set_aside(out.parent, [out.name])
    write_json(out, rec)
    return f"{rec['blind_class'] or 'not read'} -> {rec['verdict'] or 'mechanical-unresolved'}: {rec['reason'][:160]}"


def cmd_judge(ws: Path, only: list[str], workers: int) -> None:
    """Every live image not judged yet; and every image the blind reading doubts, judged before the
    doubt was known and passed then, once more with the doubt."""
    todo = []
    for phen in phenomena(ws, only):
        for img in live_images(ws, phen):
            b = blind_dir(ws, phen) / img["cid"]
            row = read_json_or_none(b / "solver.json")
            prev = read_json_or_none(b / "judge.json")
            if prev is None or (prev.get("image_sha256") != img["sha256"]) or (
                    row and row["class"] in FLAG and prev.get("blind_class") not in FLAG and prev.get("verdict") == "drawn"):
                todo.append((phen, img, row))
    print(f"judge: {len(todo)} images, {workers} at a time", flush=True)

    def one(j):
        phen, img, row = j
        try:
            print(f"{phen}/{img['cid']}: {judge_image(ws, phen, img, row)}", flush=True)
        except Exception as exc:
            print(f"{phen}/{img['cid']}: FAILED {exc!r}"[:600], flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, todo))


def cmd_report(ws: Path, only: list[str]) -> None:
    c = Counter()
    for phen in phenomena(ws, only):
        for img in live_images(ws, phen):
            b = blind_dir(ws, phen) / img["cid"]
            s = read_json(b / "solver.json")["class"] if (b / "solver.json").exists() else "not read"
            r = read_json(b / "judge.json").get("verdict") or "unresolved" if (b / "judge.json").exists() else "not judged"
            c[("real" if img["is_real"] else "counterfactual", s, r)] += 1
    for k, v in sorted(c.items()):
        print(*k, v)
