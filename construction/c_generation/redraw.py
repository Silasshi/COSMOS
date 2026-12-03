"""The redraw loop: every live image the image check (the VLM as judge beside the original image, told
what the version should show) did not call drawn is drawn again until that check calls it drawn, at
most MAX_ROUNDS rounds of PER_ROUND images. Before each round of a counterfactual version its
sentences are rewritten from the check's reasons so far (prompts/construction/c_generation/
instruction-rewriting.md); the real version keeps its frozen string and is only drawn again. A rewrite
may leave out of the shared Preserve sentence the parts describing what its version changes (only
leave out); the version then carries its own Preserve. With `removal`, a run's rewrites may name a
removal. A version passes on the first image the check, run exactly as image_check runs it for the
first checker, calls drawn; the check of image k is in rN/check-<k>/<phen_id>/. Everything is written
under image-construction/runs/<phen_id>/05-redraw/<candidate>/, round by round (rN/: the rewrite, the
images and their call records, the checks), with result.json at the end: passed, failed (every round
used) or stopped (the money ran out; the next run starts that version again, shown what the stopped
loop found). A run that ends part way (a time limit, or killed) takes the version up where it was: a
round's rewrite, the images it drew and their checks are used again. The phenomenon's own instructions, images and review are not touched
by a loop; promote puts a passed image in its place. A redraw put in place that the check flags again
starts a new loop: the earlier one moves into 05-redraw/<candidate>/attempts/<n>/.

  run       every flagged version of every phenomenon the check covers, several versions at a time,
            spending at most a given amount on images in this run and ending within a given number of
            minutes (a call is started only while the time a call of its kind takes fits); with
            retry_failed, a version whose loop used every round without passing gets one more loop
            (never a third), its rewrites shown the earlier loop's findings (the earlier loop moves
            into its attempts/). A version named in `again` gets one more loop however many it had,
            also one of a phenomenon not assembled or a version held; with a finding ("<verdict>: <what
            was seen>", one version named) it is redrawn from that finding, in place of its image
            check's, also when the check called its image drawn
  promote   put every passed redraw of a phenomenon in place of the image it replaces: the version's
            rewritten sentences go into 01-editing-instructions.json, the image and its call record into
            02-editing/ and calls/ (what they replace moves into attempts/, the VLM judge's verdict
            and blind reading of it in 04-blind/ too), and 02-editing.json is summarized again; the
            check that passed it becomes the image check's record of the image (<evaluation>/validity/
            image-check/<phen_id>/<candidate>-opus.json, its call records in calls/; the records of the
            image replaced move into attempts/). A phenomenon whose review is read back already needs
            the author's acceptance of the new images (accepted_by): its review record then names them
  recheck   the image check in force on the phenomena named: every image in place, into the image
            check's records as image_check makes them, and, for a version whose loop failed, every image
            its loops drew that its plain judgement called drawn; these are checked again into the
            round's check-<k>/, as the loop checks its own. Nothing else changes
  pick      pass a version whose loops failed with one image they drew (its file in the phenomenon's
            image folder): one the image check in force calls drawn, or, over the check, one the author
            accepts after looking at it beside the original image. result.json becomes passed with that
            image, and promote puts it in place; an author's acceptance is kept beside the check's record
            (<phen_id>/<candidate>-author.json), the check's record as it was. Naming the image in place
            with over_check records the author's acceptance of it and nothing else
  amend     the author's fix of one version's change list on the scene card (a list of operations, each
            {"op": "replace"|"add"|"remove", "fact", "to", "appearance", "like"}), where it contradicts
            the version's own causal chain line or itself; refused when the phenomenon's editing frame
            would change. The card before is kept under the scene's attempts/; 01-editing-instructions.json
            names the amended card, with the amendment. Then run the version again
"""
from __future__ import annotations

import hashlib
import re
import shutil
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cosmos import ask, config, schema, vocab
from cosmos.io import read_json, read_json_or_none, set_aside, sha256_file, stamp, write_json
from cosmos.paths import F_SCENE, PROMPTS_ROOT, Workspace
from cosmos.prompts import load_prompt
from cosmos.records import append_event

from . import editing, image_check, judge
from . import instruction as ins

REVISE_PROMPT = PROMPTS_ROOT / "construction" / "c_generation" / "instruction-rewriting.md"
STEP_REVISE = "instruction-rewriting"
MAX_ROUNDS, PER_ROUND = 3, 2
CHECKER = "opus"            # the image check's checker whose verdict decides
PASSED = ("drawn",)
schema.register(STEP_REVISE, schema.obj({"sentences": schema.arr(schema.obj({"fact": schema.S, "text": schema.S})),
                                         "leave_out": schema.arr(schema.obj({"part": schema.I, "why": schema.S}))}))
REMOVAL = ("remove", "erase", "delete", "eliminate")   # the removal verbs a run allowed to name a removal lifts from the banned words
ask.STEP_EFFORT[STEP_REVISE] = "max"
# Minutes a call of each kind may take (nine in ten of them): the rewrite (max effort), one image, one check.
REVISE_MINUTES, DRAW_MINUTES, CHECK_MINUTES = 7.5, 1.5, 0.5


class Paused(Exception):
    """The call about to start would end after the run's minutes: it is not started, and the next run takes the
    version up where it was."""


def on_time(deadline: float, minutes: float) -> None:
    if time.time() + 60 * minutes > deadline:
        raise Paused()


def loop_dir(ws: Path, phen: str, cid: str) -> Path:
    return ins.runs_dir(ws) / phen / "05-redraw" / cid


def image_checks(ws: Path) -> Path:
    """The image check's records: validity/image-check/ in the evaluation folder."""
    return config.evaluation_root() / "validity" / "image-check"


def flagged(ws: Path, only: list[str]) -> list[tuple[str, dict, dict]]:
    """(phen, image, its check) of every live image of the phenomena the check covers whose image check, of
    the image as it is now, did not call it drawn."""
    out = []
    for phen in judge.phenomena(ws, only):
        for img in judge.live_images(ws, phen):
            rec = image_check.done(image_checks(ws), {**img, "phen_id": phen}, CHECKER)
            if rec and rec["verdict"] not in PASSED and not image_check.author_accepted(image_checks(ws), {**img, "phen_id": phen}):
                out.append((phen, img, rec))
    return out


class Money:
    """What this run may still spend on images, reserved before a draw and settled after it."""
    def __init__(self, usd: float):
        self.left, self.spent, self.lock = usd, 0.0, threading.Lock()

    def reserve(self, usd: float) -> bool:
        with self.lock:
            if usd > self.left:
                return False
            self.left -= usd
            return True

    def settle(self, reserved: float, spent: float) -> None:
        with self.lock:
            self.left += reserved - spent
            self.spent += spent


def revise(ws: Path, phen: str, cid: str, rd: Path, history: list[str], deadline: float = float("inf"),
           removal: bool = False) -> tuple[str, list[dict], str]:
    """The counterfactual version's sentences rewritten from the check's findings, with the Preserve sentence it
    keeps (the shared one, or the shared one with parts describing what this version changes left out); the
    round's rewrite.json, once written, is used again. With removal, a sentence may name a removal. Returns the
    string to send, the sentences and the Preserve kept."""
    done = read_json_or_none(rd / "rewrite.json")
    if done:
        return done["sent"], done["sentences"], done.get("preserve") or read_json(ins.run_dir(ws, phen) / "01-editing-instructions.json")["payload"]["preserve"]
    on_time(deadline, REVISE_MINUTES)
    card = ins.load_card(ws, phen)
    prompts = read_json(ins.run_dir(ws, phen) / "01-editing-instructions.json")
    payload, fz, fr = prompts["payload"], ins.frozen(), prompts["frame"]
    words = ([w for w in fz["negation"] if not (removal and w in REMOVAL)] + fz["status"] + vocab.comparative_terms()
             + vocab.marker_words() + ins.law_names(card))
    slots = ins.writer_slots(card, fr)
    block = next(b for b in slots["versions"].split("\n\n") if b.startswith(f"{cid} ("))
    current = next(v for v in payload["versions"] if v["id"] == cid)
    parts = preserve_parts(payload["preserve"])
    check = revise_check(fr, ins.kept_facts(card, fr), words, len(parts))
    reply, errors = ask.ask(rd, STEP_REVISE, REVISE_PROMPT,
                            {"grid": slots["grid"], "subject": slots["subject"], "frame": slots["frame"], "version": block,
                             "kept": slots["kept"], "preserve": "\n".join(f"{i}. {t}" for i, t in enumerate(parts, 1)),
                             "removal": ("allowed in this run: where a feature of the photograph is gone in this version, one sentence may "
                                         "name it and say to remove it, followed by what is there in its place") if removal else
                                        "not allowed: state what is there in its place",
                             "current": "\n".join(f"{s['fact']}: {s['text']}" for s in current["sentences"]),
                             "history": "\n".join(history), "banned": ", ".join(sorted(set(words)))}, [], check)
    if errors:
        raise RuntimeError(f"{phen}/{cid}: the rewrite failed its check: {'; '.join(errors)[:300]}")
    out = {x["part"] for x in reply["leave_out"]}
    kept = kept_preserve(parts, out)
    sent = ins.assemble(fz, [s["text"] for s in reply["sentences"]], kept)
    write_json(rd / "rewrite.json", {"sent": sent, "sentences": reply["sentences"], "preserve": kept,
                                     "left_out": reply["leave_out"], "removal": removal, "history": history})
    return sent, reply["sentences"], kept


def preserve_parts(text: str) -> list[str]:
    """The parts a Preserve sentence's commas, semicolons and full stops divide it into, each as written."""
    return [x for x in re.split(r"(?<=[,;.])\s+", text.strip()) if x]


def kept_preserve(parts: list[str], left_out: set[int]) -> str:
    """The parts not left out (numbered from 1), in order and as written; the first capitalized, the last
    closing with a full stop."""
    kept = [t for i, t in enumerate(parts, 1) if i not in left_out]
    if len(kept) == len(parts):
        return " ".join(parts)
    text = re.sub(r"[,;]$", ".", " ".join(kept).rstrip())
    text = text if text.endswith(".") else text + "."
    return text[:1].upper() + text[1:]


def revise_check(fr: list[str], kept: list[str], words: list[str], n_parts: int = 0):
    """The rewrite's sentences: every fact of the frame in order, each with one sentence or several in a
    row; then, if any, sentences for kept facts, each once; none empty, none with a banned word. The parts of
    the shared Preserve left out (of n_parts): each a numbered part, named once, with a reason; one part kept."""
    def check(p: dict) -> list[str]:
        sents = p.get("sentences") or []
        fids = [s.get("fact") for s in sents]
        runs = [f for i, f in enumerate(fids) if i == 0 or f != fids[i - 1]]
        tail = runs[len(fr):]
        errs = [] if runs[:len(fr)] == fr and all(f in kept for f in tail) and len(set(tail)) == len(tail) else [
            f"sentences: the facts {fr} in this order, each with one sentence or several in a row, then only facts "
            f"every version keeps {kept}, each once; got {fids}"]
        for s in sents:
            t = (s.get("text") or "").strip()
            if not t:
                errs.append(f"{s.get('fact')}: empty sentence")
            hits = ins.banned_in(t, words)
            if hits:
                errs.append(f"{s.get('fact')}: banned words or cell names {sorted(set(hits))}: {t}")
        if n_parts:
            out = [x.get("part") for x in p.get("leave_out") or []]
            if (any(not isinstance(n, int) or not 1 <= n <= n_parts for n in out) or len(set(out)) != len(out)
                    or len(out) >= n_parts or any(not (x.get("why") or "").strip() for x in p.get("leave_out") or [])):
                errs.append(f"leave_out: numbered parts 1 to {n_parts}, each once with a reason, at least one part kept; got {out}")
        return errs
    return check


def drawn(rd: Path, cid: str, k: int, sha: str) -> dict | None:
    """Image k of the round, drawn from this string by a run that ended part way, with its call record."""
    for f in sorted((rd / "calls").glob(f"edit-{cid}-{k}-*.json"), reverse=True):
        rec = read_json(f)
        out = rec.get("output") or {}
        if out and rec.get("sent_sha256") == sha and (rd / out["file"]).exists() and sha256_file(rd / out["file"]) == out["sha256"]:
            return rec
    return None


def check(ws: Path, into: Path, img: dict, deadline: float) -> dict:
    """The image check of one drawn image, as image_check makes it for its first checker (the record on
    file for this image is used again) -> into/<phen_id>/<candidate>-opus.json; returns the record."""
    if not image_check.done(into, img, CHECKER):
        on_time(deadline, CHECK_MINUTES)
    rec = image_check.check_image(ws, into, img, CHECKER, config.commit())
    if rec is None:
        raise RuntimeError(f"{img['phen_id']}/{img['cid']}: the image check failed outside the model")
    return rec


def loop(ws: Path, phen: str, img: dict, first_judgement: dict, money: Money, retry: bool = False,
         deadline: float = float("inf"), named: bool = False, removal: bool = False) -> dict:
    """Rounds until an image is found drawn, the rounds run out, or the money does; result.json. first_judgement
    is the image check's record of the image under review (its finding given with a finding); a version
    named (named) whose loop failed gets one more however many it had."""
    ld = loop_dir(ws, phen, img["cid"])
    earlier = []
    if (ld / "result.json").exists():
        done = read_json(ld / "result.json")
        again = done.get("promoted") and done["image"]["sha256"] == img["sha256"]   # the redraw put in place, flagged again
        tried = sum(1 for f in (ld / "attempts").glob("*/result.json") if read_json(f)["state"] == "failed")
        if (done["state"] == "failed" and (named or (retry and not tried))) or done["state"] == "stopped":   # one more loop, or the money ran out
            again = True
            earlier = [f"earlier loop, round {r['round']}, image {lk['k']}: {lk['verdict']}: {lk['reason']}"
                       for r in done["rounds"] for lk in r["judgements"] if lk.get("verdict")]
        if not again:
            return done
        set_aside(ld, [f.name for f in ld.iterdir() if f.name != "attempts"])
    d = ins.run_dir(ws, phen)
    base = read_json(d / "02-base.json")
    png = (d / base["working_base"]).read_bytes()
    base_sha, size = sha256_file(d / base["working_base"]), tuple(base["working_size"])
    each = editing.price_per_image(*size)
    prompts = read_json(d / "01-editing-instructions.json")
    history = [f"the image under review: {first_judgement['verdict']}: {first_judgement['reason']}"] + earlier
    rounds = []
    for r in range(1, MAX_ROUNDS + 1):
        rd = ld / f"r{r}"
        if img["is_real"]:
            sent, sentences, kept = ins.assemble_real(ins.frozen()), [], {}
        else:
            sent, sentences, preserve = revise(ws, phen, img["cid"], rd, history, deadline, removal)
            kept = {"preserve": preserve}
        sha = hashlib.sha256(sent.encode("utf-8")).hexdigest()
        judgements = []
        for k in range(1, PER_ROUND + 1):
            rec = drawn(rd, img["cid"], k, sha)
            if rec is None:
                on_time(deadline, DRAW_MINUTES)
                if not money.reserve(each):
                    return finish(ld, {"state": "stopped", "why": "the money for this run ran out", "rounds": rounds + [
                        {"round": r, "sent": sent, "sentences": sentences, **kept, "judgements": judgements}]})
                rec = {}
                try:
                    rec = editing.call_edit(rd, png, base_sha, size, img["cid"], k, sent, sha, prompts["prompt_version"] + " + revise")
                finally:
                    money.settle(each, rec.get("cost_usd") or 0.0)
            if not rec.get("output"):
                judgements.append({"k": k, "drawn": False, "error": str(rec.get("error"))[:300]})
                continue
            rel = (rd / rec["output"]["file"]).relative_to(d).as_posix()
            cand = {**{f: first_judgement[f] for f in ("phen_id", "phenomenon_name_id", "batch", "cid", "is_real")},
                    "file": (d / rel).relative_to(ws).as_posix(), "sha256": rec["output"]["sha256"]}
            lk = check(ws, rd / f"check-{k}", cand, deadline)
            judgements.append({"k": k, "file": rel, "sha256": rec["output"]["sha256"], "cost_usd": rec.get("cost_usd"),
                          "verdict": lk["verdict"], "reason": lk["reason"]})
            history.append(f"round {r}, image {k}: {lk['verdict']}: {lk['reason']}")
            if lk["verdict"] in PASSED:
                return finish(ld, {"state": "passed", "image": judgements[-1], "sent": sent, "sentences": sentences, **kept,
                                   "rounds": rounds + [{"round": r, "sent": sent, "sentences": sentences, **kept, "judgements": judgements}]})
        rounds.append({"round": r, "sent": sent, "sentences": sentences, **kept, "judgements": judgements})
    return finish(ld, {"state": "failed", "why": f"no image found drawn in {MAX_ROUNDS} rounds", "rounds": rounds})


def in_place(ws: Path, phen: str) -> list[dict]:
    """Every image of the phenomenon's review record as the image check takes it (its file from the workspace)."""
    d, card = ins.run_dir(ws, phen), read_json(Workspace(ws).run(phen) / F_SCENE)
    return [{"phen_id": phen, "phenomenon_name_id": card["phenomenon_name_id"], "batch": "", "cid": v["candidate_id"], "is_real": v["is_real"],
             "file": (d / v["image"]["file"]).relative_to(ws).as_posix(), "sha256": v["image"]["sha256"]}
            for v in read_json(d / "03-review.json")["variants"]]


def plain_drawn(ws: Path, phen: str, cid: str) -> list[tuple[Path, int, str]]:
    """(round folder, k, sha256) of every image the version's loops drew whose plain judgement, made before any
    blind reader's doubt (rN/judge-<k>.json, or an earlier one set aside under rN/attempts/), called it drawn; each
    image once, the newest first. A judgement set aside with an image since drawn again in its place is of no
    image on file."""
    out = {}
    for f in loop_dir(ws, phen, cid).glob("**/judge-*.json"):
        rec = read_json(f)
        if rec.get("verdict") in PASSED:
            k = int(f.stem.split("-")[1])
            rd = next(p for p in f.parents if p.name[:1] == "r" and p.name[1:].isdigit())
            if sha256_file(rd / "02-editing" / cid / f"{k}.png") != rec["image_sha256"]:
                if f.parent == rd:
                    raise SystemExit(f"{f}: its round's image is not the one it was of")
                continue
            out[rec["image_sha256"]] = max(out.get(rec["image_sha256"], (rec["written"], rd, k)), (rec["written"], rd, k))
    return [(rd, k, sha) for sha, (_, rd, k) in sorted(out.items(), key=lambda x: x[1][0], reverse=True)]


def cmd_recheck(ws: Path, only: list[str], workers: int, minutes: float = 0) -> None:
    deadline = time.time() + 60 * minutes if minutes else float("inf")
    jobs = []
    for phen in only:
        for img in in_place(ws, phen):
            jobs.append((image_checks(ws), img))
            res = read_json_or_none(loop_dir(ws, phen, img["cid"]) / "result.json")
            if res and res["state"] == "failed":
                jobs += [(rd / f"check-{k}", {**img, "file": (rd / "02-editing" / img["cid"] / f"{k}.png").relative_to(ws).as_posix(),
                                               "sha256": sha}) for rd, k, sha in plain_drawn(ws, phen, img["cid"])]
    print(f"recheck: {len(jobs)} images, {workers} at a time", flush=True)

    def one(j):
        into, img = j
        try:
            rec = check(ws, into, img, deadline)
            print(f"{img['phen_id']}/{img['cid']} {img['file'].split(img['phen_id'] + '/', 1)[1]}: {rec['verdict']}", flush=True)
        except Paused:
            print(f"{img['phen_id']}/{img['cid']}: paused; the next run goes on from here", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, jobs))


def author_record(img: dict, check_rec: dict | None, by: str, why: str) -> dict:
    return {"phen_id": img["phen_id"], "cid": img["cid"], "image": {"file": img["file"], "sha256": img["sha256"]},
            "verdict": "drawn", "by": by, "why": why, "at": stamp(),
            "check_verdict": (check_rec or {}).get("verdict", ""), "check_reason": (check_rec or {}).get("reason", "")}


def pick(ws: Path, phen: str, cid: str, image: str, by: str, why: str, over_check: bool = False) -> None:
    d = ins.run_dir(ws, phen)
    now = next(i for i in in_place(ws, phen) if i["cid"] == cid)
    if (d / image).resolve() == (ws / now["file"]).resolve():          # the image in place, accepted over its check
        if not over_check:
            raise SystemExit(f"{phen}/{cid}: {image} is the image in place; only the author's acceptance over the check applies")
        rec = image_check.done(image_checks(ws), now, CHECKER)
        if rec is None:
            raise SystemExit(f"{phen}/{cid}: the image in place has no image check on file; run recheck first")
        write_json(image_checks(ws) / phen / f"{cid}-author.json", author_record(now, rec, by, why))
        print(f"{phen}/{cid}: the image in place accepted by {by} over the check ({rec['verdict']})", flush=True)
        return
    ld, f = loop_dir(ws, phen, cid), d / image
    res = read_json(ld / "result.json")
    if res["state"] != "failed":
        raise SystemExit(f"{phen}/{cid}: its loop {res['state']}; pick takes a version whose loops failed")
    rd, k = f.parents[2], int(f.stem)                                    # the round folder: rN/02-editing/<cid>/<k>.png
    rec = image_check.done(rd / f"check-{k}", {"phen_id": phen, "cid": cid, "sha256": sha256_file(f)}, CHECKER)
    if rec is None:
        raise SystemExit(f"{phen}/{cid}: {image} has no image check on file; run recheck first")
    if rec["verdict"] not in PASSED and not over_check:
        raise SystemExit(f"{phen}/{cid}: the image check calls {image} {rec['verdict']}; only the author's acceptance over the check passes it")
    rnd = next(r for r in read_json(rd.parent / "result.json")["rounds"] if r["round"] == int(rd.name[1:]))
    write_json(ld / "result.json", {**{x: v for x, v in res.items() if x != "why"}, "state": "passed",
                                    "image": {"k": k, "file": image, "sha256": rec["image"]["sha256"],
                                              "verdict": rec["verdict"], "reason": rec["reason"]},
                                    "sent": rnd["sent"], "sentences": rnd["sentences"],
                                    **({"preserve": rnd["preserve"]} if rnd.get("preserve") else {}),
                                    "picked": {"at": stamp(), "by": by, "why": why, "over_check": over_check,
                                               "failed_why": res.get("why", "")}})
    print(f"{phen}/{cid}: passed with {image} ({rec['verdict']}{', accepted over the check' if over_check else ''})", flush=True)


def amend(ws: Path, phen: str, cid: str, ops: list[dict], by: str, why: str, fields: dict | None = None,
          arrow: dict | None = None) -> None:
    """The author's fix of one version's change list on the scene card, where it contradicts the version's own
    causal chain line or itself, or a redesign of the version: each op replaces, adds or removes one change by its
    fact; fields replaces the candidate's own fields (constant, refs, reason); arrow ({"en", "rl"}) replaces the
    version's line in 03-causal-chain.json, which the image check reads. Refused when the phenomenon's editing frame
    would change (the other versions' sentences were written from that frame). The card and the chain record before
    are kept under attempts/, 01-editing-instructions.json (its earlier record kept the same way) names the amended card,
    with the amendment, and the event goes to events.jsonl."""
    scene, d = Workspace(ws).run(phen), ins.run_dir(ws, phen)
    card = read_json(scene / F_SCENE)
    cand = next(c for c in card["candidates"] if c["id"] == cid)
    if cand["is_real"]:
        raise SystemExit(f"{phen}/{cid}: the real version changes no fact")
    changes = list(cand.get("changes") or [])
    for op in ops:
        at = [i for i, ch in enumerate(changes) if ch["fact"] == op["fact"]]
        entry = {"fact": op["fact"], "to": op.get("to", ""), "appearance": op.get("appearance", ""), "like": op.get("like", "")}
        if op["op"] == "remove" and len(at) == 1:
            changes.pop(at[0])
        elif op["op"] == "replace" and len(at) == 1:
            changes[at[0]] = entry
        elif op["op"] == "add" and not at:
            changes.append(entry)
        else:
            raise SystemExit(f"{phen}/{cid}: cannot {op['op']} {op['fact']} ({len(at)} on the card)")
    before = ins.frame(card)
    cand["changes"] = changes
    for k, v in (fields or {}).items():
        if k not in ("constant", "refs", "reason", "x_star"):
            raise SystemExit(f"{phen}/{cid}: amend does not change the field {k}")
        cand[k] = v
    if ins.frame(card) != before:
        raise SystemExit(f"{phen}/{cid}: the amendment changes the editing frame {before} -> {ins.frame(card)}")
    old_sha = sha256_file(scene / F_SCENE)
    set_aside(scene, [F_SCENE])
    write_json(scene / F_SCENE, card)
    prompts = read_json(d / "01-editing-instructions.json")
    set_aside(d, ["01-editing-instructions.json"])
    if arrow:
        chain = read_json(d / "03-causal-chain.json")
        v = next(x for x in chain["payload"]["versions"] if x["id"] == cid)
        set_aside(d, ["03-causal-chain.json"])
        v.update(en=arrow["en"], rl=arrow["rl"])
        chain.setdefault("amended", []).append({"at": stamp(), "by": by, "why": why, "candidate": cid})
        write_json(d / "03-causal-chain.json", chain)
    prompts.setdefault("amended", []).append({"at": stamp(), "by": by, "why": why, "candidate": cid, "ops": ops,
                                              "fields": fields or {}, "arrow": arrow or {}, "card_sha256_before": old_sha})
    prompts["card_sha256"] = sha256_file(scene / F_SCENE)
    write_json(d / "01-editing-instructions.json", prompts)
    retire_checks(ws, phen, cid)
    append_event(ws, phen, {"time": stamp(), "who": by, "event": "change list amended by the author", "candidate_id": cid,
                            "what": f"{cid}: " + "; ".join(f"{o['op']} {o['fact']}" for o in ops), "why": why})
    print(f"{phen}/{cid}: change list amended ({len(ops)} op(s)); the frame is unchanged", flush=True)


def retire_checks(ws: Path, phen: str, cid: str) -> list[Path]:
    """The image check's records of a version whose change list was amended were made against the list before: they
    move into <phen_id>/before-amendment/<stamp>/, out of the reach of the reuse that looks in place and under attempts/,
    so the version's images are checked again against the amended list. Returns the files moved."""
    od = image_checks(ws) / phen
    files = [f for f in od.glob(f"{cid}-*.json")] + [f for f in od.glob(f"attempts/*/{cid}-*.json")]
    if not files:
        return []
    dst = od / "before-amendment" / stamp()
    for f in files:
        to = dst / f.relative_to(od)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(f), str(to))
    return files


def finish(ld: Path, rec: dict) -> dict:
    rec.update(written=stamp(), prompt_version=load_prompt(REVISE_PROMPT).version,
               cost_usd=round(sum(lk.get("cost_usd") or 0.0 for r in rec["rounds"] for lk in r["judgements"]), 6))
    write_json(ld / "result.json", rec)
    return rec


def cmd_run(ws: Path, only: list[str], workers: int, max_usd: float, retry: bool = False, minutes: float = 0,
            again: list[str] = (), finding: str = "", removal: bool = False) -> None:
    todo = flagged(ws, only)
    for phen, cid in (a.split("/") for a in again if not finding):     # a version named, though its phenomenon is not
        if not any((j[0], j[1]["cid"]) == (phen, cid) for j in todo):   # assembled or the version is held (set aside)
            img = next(i for i in in_place(ws, phen) if i["cid"] == cid)
            rec = image_check.done(image_checks(ws), img, CHECKER)
            if rec and rec["verdict"] not in PASSED and not image_check.author_accepted(image_checks(ws), img):
                todo.append((phen, img, rec))
    if finding:                         # the one version named, redrawn from the finding given, flagged or not
        [(phen, cid)] = [a.split("/") for a in again]
        img = next(i for i in judge.live_images(ws, phen) if i["cid"] == cid)
        verdict, _, reason = finding.partition(": ")
        first = {**image_check.done(image_checks(ws), {**img, "phen_id": phen}, CHECKER), "verdict": verdict, "reason": reason}
        todo = [j for j in todo if (j[0], j[1]["cid"]) != (phen, cid)] + [(phen, img, first)]
    money = Money(max_usd)
    deadline = time.time() + 60 * minutes if minutes else float("inf")
    print(f"redraw: {len(todo)} flagged images, {workers} at a time, at most {max_usd:.2f} USD", flush=True)

    def one(j):
        phen, img, first = j
        try:
            res = loop(ws, phen, img, first, money, retry, deadline, f"{phen}/{img['cid']}" in again, removal)
            print(f"{phen}/{img['cid']}: {res['state']} after {len(res['rounds'])} round(s), ${res.get('cost_usd', 0)}"
                  + (f": {res['image']['reason'][:140]}" if res["state"] == "passed" else ""), flush=True)
        except Paused:
            print(f"{phen}/{img['cid']}: paused; the next run goes on from here", flush=True)
        except editing.Stop as exc:
            print(f"{phen}/{img['cid']}: STOPPED: {exc}", flush=True)
        except Exception as exc:
            print(f"{phen}/{img['cid']}: FAILED {exc!r}"[:600], flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, todo))
    print(f"spent this run: {money.spent:.4f} USD", flush=True)


def promote(ws: Path, phen: str, by: str, why: str, accepted_by: str = "") -> list[str]:
    """Put the phenomenon's passed, not yet promoted redraws in place; returns the versions promoted."""
    d = ins.run_dir(ws, phen)
    results = {f.parent.name: (f, read_json(f)) for f in sorted((d / "05-redraw").glob("*/result.json"))}
    passed = {cid: (f, r) for cid, (f, r) in results.items() if r["state"] == "passed" and not r.get("promoted")}
    if not passed:
        return []
    review_f = d / "03-review.json"
    if review_f.exists() and not accepted_by:
        raise SystemExit(f"{phen}: its review is read back; the new images need the author's acceptance (accepted_by)")
    checks = {}                                    # the check that passed each image: rN/check-<k>/<phen_id>/
    for cid, (_, r) in passed.items():
        src = (d / r["image"]["file"]).parents[2] / f"check-{r['image']['k']}" / phen
        checks[cid] = (src, read_json(src / f"{cid}-{CHECKER}.json"))
        if checks[cid][1]["image"]["sha256"] != r["image"]["sha256"] or (
                checks[cid][1]["verdict"] not in PASSED and not (r.get("picked") or {}).get("over_check")):
            raise SystemExit(f"{phen}/{cid}: the check on file did not pass this image")
    prompts, fz = read_json(d / "01-editing-instructions.json"), ins.frozen()
    for cid, (_, r) in passed.items():
        if r["sentences"]:
            ver = next(v for v in prompts["payload"]["versions"] if v["id"] == cid)
            ver["sentences"] = r["sentences"]
            if r.get("preserve") and r["preserve"] != prompts["payload"]["preserve"]:
                ver["preserve"] = r["preserve"]               # this version's Preserve, the parts it changes left out
            else:
                ver.pop("preserve", None)
        var = next(v for v in prompts["variants"] if v["candidate_id"] == cid)
        var.update(sent=r["sent"], sent_sha256=hashlib.sha256(r["sent"].encode("utf-8")).hexdigest())
        if var["sent"] != ins.sent_for(fz, var, prompts["payload"]):
            raise SystemExit(f"{phen}/{cid}: the redraw's string is not the assembly of its sentences")
    prompts.setdefault("revised", []).append({"at": stamp(), "candidates": sorted(passed), "by": by, "why": why})
    set_aside(d, ["01-editing-instructions.json", "02-editing.json"] + [f"02-editing/{cid}" for cid in passed])
    write_json(d / "01-editing-instructions.json", prompts)
    for cid, (_, r) in passed.items():
        img = r["image"]
        dst = d / "02-editing" / cid / "1.png"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(d / img["file"], dst)
        rd = (d / img["file"]).parents[2]                                  # the round folder: rN/02-editing/<cid>/<k>.png
        rec = next(x for x in (read_json(f) for f in sorted((rd / "calls").glob(f"edit-{cid}-*.json")))
                   if (x.get("output") or {}).get("sha256") == img["sha256"])
        write_json(d / "calls" / f"edit-{cid}-1-promoted-{stamp()}.json",
                   {**rec, "k": 1, "output": {**rec["output"], "file": f"02-editing/{cid}/1.png"}, "promoted_from": img["file"]})
        bd = judge.blind_dir(ws, phen) / cid             # the construction's own judgement and blind reading were of the image replaced
        if bd.exists():
            set_aside(bd, [f.name for f in bd.iterdir() if f.is_file()])
    ed = editing.summarize(ws, phen)
    if ed["state"] != "done":
        raise SystemExit(f"{phen}: after promotion the images have problems: {ed['problems']}")
    if review_f.exists():
        rv = read_json(review_f)
        by_cid = {v["candidate_id"]: v for v in ed["variants"]}
        for v in rv["variants"]:
            if v["candidate_id"] in passed:
                i = by_cid[v["candidate_id"]]["images"][0]
                v["image"] = {"file": i["file"], "sha256": i["sha256"], "k": i["k"], "generation_id": i["generation_id"], "served": i["served"]}
                v["redrawn"] = {"accepted_by": accepted_by, "at": stamp(), "why": why}
        set_aside(d, ["03-review.json"])
        write_json(review_f, rv)
    od = image_checks(ws) / phen
    for cid, (src, rec) in checks.items():       # the image check's record of the image now in place
        set_aside(od, [f.name for f in od.glob(f"{cid}-*.json")])
        now = (d / "02-editing" / cid / "1.png").relative_to(ws).as_posix()
        write_json(od / f"{cid}-{CHECKER}.json", {**rec, "image": {**rec["image"], "file": now}, "promoted_from": rec["image"]["file"]})
        if (p := passed[cid][1].get("picked") or {}).get("over_check"):
            write_json(od / f"{cid}-author.json", author_record({"phen_id": phen, "cid": cid, "file": now, "sha256": rec["image"]["sha256"]},
                                                              rec, p["by"], p["why"]))
        (od / "calls").mkdir(parents=True, exist_ok=True)
        for f in sorted((src / "calls").glob("*.json")):
            shutil.copyfile(f, od / "calls" / f.name)
    for cid, (f, r) in passed.items():
        write_json(f, {**r, "promoted": stamp()})
        append_event(ws, phen, {"time": stamp(), "who": by, "event": "redrawn image put in place", "candidate_id": cid,
                                "what": f"{cid}: the redraw of round {len(r['rounds'])} replaces the image; the earlier one is in attempts/"
                                + (f"; accepted by {accepted_by}" if accepted_by else ""), "why": why})
    print(f"{phen}: {', '.join(sorted(passed))} put in place", flush=True)
    return sorted(passed)


def cmd_report(ws: Path, only: list[str]) -> None:
    c, usd = Counter(), 0.0
    for phen, img, _ in flagged(ws, only):
        f = loop_dir(ws, phen, img["cid"]) / "result.json"
        r = read_json(f) if f.exists() else {"state": "not run", "rounds": []}
        c[(("real" if img["is_real"] else "counterfactual"), r["state"], len(r["rounds"]))] += 1
        usd += r.get("cost_usd") or 0.0
    for k, v in sorted(c.items()):
        print(*k, v)
    print(f"spent on redraws: {usd:.2f} USD")
