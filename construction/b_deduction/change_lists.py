"""Visual-based derivation: the real check and the change lists.

Code checks the design against the real form before any call (the real check, the candidates the real
image rules out). One call then derives, for every gold world left, the change list that turns the real
image into it; code compares each change list with the card and demotes the worlds that fail.
"""

from __future__ import annotations

import json
import sys

from cosmos import config
from cosmos.io import need, retire, write_json
from cosmos.schema import B, I, S, arr, obj, register
from cosmos.ask import ask
from cosmos.paths import D_PRE, D_READ, F_CHANGE_LISTS, F_DESIGN
from cosmos.forms import PEAK_FORMS, THRESHOLD_FORMS
from cosmos.vocab import comparative_terms

from .common import PROMPTS, Call, JUDGED, UNCLEAR, has_word, load_card, norm, step_dir
from .image_reading import fact_index, load_facts, shown_facts, usable_fact
from .screening import original_image_path
from .text_derivation import allowed, card_for_design, orient

register("change-lists", obj({
        "counterfactuals": arr(obj({
            "id": S, "steps": arr(S), "pivot_step": I,
            "changes": arr(obj({"fact": S, "to": S, "appearance": S, "like": S})),
            "derivable": B, "reason": S,
        })),
    }))



def facts_of_question(fx: dict, q: str) -> list[dict]:
    """The usable non-locate facts of one question."""
    return [f for f in fx["facts"] if f["q"] == q and f["kind"] != "locate" and usable_fact(f)]


def target_only(al: dict[str, set[str]], fx: dict) -> dict[str, set[str]]:
    """Allowed answers on the questions about the target observation alone (each fact carries what its
    question serves). Whether a form looks unlike reality, and so may be drawn or shown, is decided there;
    paired manifestations must follow the form but never make a form drawable on their own."""
    tq = {f["q"] for f in fx["facts"] if f.get("serves") == "target"}
    return {q: a for q, a in al.items() if q in tq}


def paired_ids(ed: dict, fx: dict) -> set[str]:
    """The paired manifestations of an original image: the facts its design declares paired and every fact of a
    question that serves paired. Everything in the picture that depends on the law under test changes with
    it, so each of them is addressed in every change list and none is kept by the Preserve sentence."""
    return set(ed.get("paired") or []) | {f["id"] for f in fx["facts"] if f.get("serves") == "paired"}


def real_entry(cardv: dict) -> dict:
    return next(m for m in cardv["menu"] if m.get("is_real"))


def explains(m: dict, fx: dict, changes: dict[str, str] | None = None) -> bool:
    """Whether a menu entry explains a picture: every usable whole-picture fact the entry predicts (the
    target and the paired manifestations), after the changes if any, reads one of the answers it allows."""
    return all((changes or {}).get(f["id"], f["answer"]) in al
               for q, al in allowed(m).items() for f in facts_of_question(fx, q))


def drawable(m: dict, cardv: dict, fx: dict) -> bool:
    """Whether a counterfactual can be drawn on this original image: some whole-picture target question with
    a usable fact, on which the entry allows an answer the real form does not."""
    ra = allowed(real_entry(cardv))
    return any(al - ra.get(q, set()) and facts_of_question(fx, q) for q, al in target_only(allowed(m), fx).items())


def real_check(cardv: dict, fx: dict) -> tuple[str, list[str], list[str]]:
    """The original image against the real form. A question the real form predicts (target or paired) that the
    original image reads outside the real form's answers is set aside: it cannot judge forms on this
    original image. The original image fails when no target question agrees (real-mismatch), or when no
    remaining look question reads the look or one reads another answer (real-look-missing).
    Returns (death, notes, questions set aside)."""
    real = real_entry(cardv)
    ra = allowed(real)
    out = [f"{f['id']}: the original image shows {f['answer']!r}; the real form allows {sorted(al)}"
           for q, al in ra.items() for f in facts_of_question(fx, q) if f["answer"] not in al]
    aside = sorted({q for q, al in ra.items() for f in facts_of_question(fx, q) if f["answer"] not in al})
    if aside and not any(q not in aside and facts_of_question(fx, q) for q in target_only(ra, fx)):
        return "real-mismatch", out, aside
    out = [f"set aside: {o}" for o in out]
    seen, missing = False, []
    for e in [e for e in real.get("look") or [] if e["q"] not in aside]:
        want = {norm(a) for a in e.get("answers") or []}
        for f in facts_of_question(fx, e["q"]):
            if f["answer"] in want:
                seen = True
            else:
                missing.append(f"{f['id']}: the original image shows {f['answer']!r}; the real look needs {sorted(want)}")
    if not missing and not seen:
        missing.append(f"none of the look questions {[e['q'] for e in real.get('look') or [] if e['q'] not in aside]} is read, "
                       "so the original image does not show the real look")
    return ("real-look-missing" if missing else ""), out + missing, aside


def without_questions(fx: dict, qs: list[str]) -> dict:
    """The facts with the facts of the given questions removed (questions set aside by the real check)."""
    return {**fx, "facts": [f for f in fx["facts"] if f["q"] not in set(qs)]}


def values_short(form: str, x: dict, x_type: str) -> str:
    """Why the values of x on this original image cannot show this form, or an empty string."""
    if x_type == "binary":
        return ""
    n = len({norm(v.get("value")) for v in x.get("values") or []})
    if form in PEAK_FORMS and n < 3:
        return f"a peak or valley needs three values of x; the picture carries {n}"
    if form in THRESHOLD_FORMS:
        tb = x.get("threshold_basis") or {}
        sides = {s.get("side") for s in tb.get("sides") or []}
        if sides != {"below", "above"} or not (tb.get("refs") or tb.get("sentences")):
            return "a threshold form needs values on both sides of the threshold, with a basis"
    return ""


def short_of_values(cands: list[dict], menu: dict, x: dict, x_type: str) -> dict[str, str]:
    """Counterfactual candidates whose form needs more values of x than this original image carries: they
    are dropped (not drawn, and not kept as a written option no picture can rule out)."""
    return {c["id"]: f"dropped: {why}" for c in cands if (why := values_short(menu[c["menu_id"]]["form"], x, x_type))}


def decide_before_change_lists(cands: list[dict], menu: dict, cardv: dict, fx: dict) -> dict[str, str]:
    """Every picture of the phenomenon must be explained by exactly one candidate. On the real
    original image: a counterfactual candidate that also explains it is dropped; a gold candidate that
    cannot be drawn on it becomes a distractor. Returns candidate id -> decision."""
    status = {c["id"]: "dropped: the real image does not rule it out" for c in cands if explains(menu[c["menu_id"]], fx)}
    for c in cands:
        if c["role"] == "gold" and c["id"] not in status and not drawable(menu[c["menu_id"]], cardv, fx):
            status[c["id"]] = "distractor: no readable target fact here can take an answer the real form does not allow"
    return status


def before_change_lists(crec: dict, sk: dict, fx: dict) -> dict:
    """Every check on a designed original image that needs no model call, run before the selection (cmd_design)
    and again, on the same records, before change lists (cmd_change_lists): the card turned to the
    design's sides; the real check (a question the original image reads outside the real form, while
    others agree, is set aside); counterfactual candidates whose form needs more values of x than
    the original image carries are dropped (short_of_values); then decide_before_change_lists. Returns the
    oriented card (cardv), the facts without the questions set aside (fx), the death ("" when the
    original image passes; real-mismatch, real-look-missing, or no-gold-world when no gold is left to
    derive) and why, the real-check notes, the questions set aside, the menu, the counterfactual
    candidates, the decisions so far (status) and the golds left for change lists (cf)."""
    cardv = {**orient(card_for_design(crec), (sk.get("x") or {}).get("high_side", "")),
             "_questionnaire": crec["payload"]["questionnaire"]}
    death, notes, aside = real_check(cardv, fx)
    out = {"cardv": cardv, "fx": fx, "death": death, "why": "; ".join(notes), "real_check": notes, "set_aside": aside,
           "menu": {m["id"]: m for m in cardv["menu"]}, "cands": [], "status": {}, "cf": []}
    if death:
        return out
    fx, menu = without_questions(fx, aside), out["menu"]       # set-aside questions judge no form on this original image
    cands = [c for c in sk["candidates"] if not menu[c["menu_id"]].get("is_real")]
    short = short_of_values(cands, menu, sk["x"], cardv["law"]["x"]["type"])
    status = {**decide_before_change_lists([c for c in cands if c["id"] not in short], menu, cardv, fx), **short}
    cf = [c for c in cands if c["role"] == "gold" and c["id"] not in status]
    out.update(fx=fx, cands=cands, status=status, cf=cf)
    if not cf:
        out.update(death="no-gold-world", why="no gold is left to derive: " + "; ".join(f"{k} {v}" for k, v in status.items()))
    return out


def decide_after_change_lists(cands: list[dict], cf: list[dict], menu: dict, fx: dict, traces: list[dict],
                           status: dict[str, str]) -> dict[str, str]:
    """A gold world that is not derivable becomes a distractor; then, on each gold world's changed
    picture in turn, every other candidate that also explains it is dropped (a dropped gold loses
    its picture)."""
    status = dict(status)
    by = {e["id"]: e for e in traces}
    real = next(m for m in menu.values() if m.get("is_real"))
    ra = allowed(real)
    for c in cf:
        if not by[c["id"]]["derivable"]:
            status[c["id"]] = "distractor: " + (by[c["id"]].get("reason") or "no definite picture follows")
            continue
        # the step derived the picture without seeing the card's answers: compare, and demote on a mismatch
        changes = {ch["fact"]: norm(ch["to"]) for ch in by[c["id"]]["changes"]}
        read = [(q, f["id"], changes.get(f["id"], f["answer"])) for q in ra for f in facts_of_question(fx, q)]
        al = allowed(menu[c["menu_id"]])
        off = [f"{fid} reads {a!r}, the card allows {sorted(al.get(q, set()))}" for q, fid, a in read if a not in al.get(q, set())]
        if off:
            status[c["id"]] = "distractor: the derived picture does not match the card's answers for this form: " + "; ".join(off)
        elif not any(a not in ra[q] for q, _, a in read if q in target_only(ra, fx)):
            status[c["id"]] = "distractor: the derived picture still shows the real law"
    for c in cf:
        if c["id"] in status:
            continue
        changes = {ch["fact"]: norm(ch["to"]) for ch in by[c["id"]]["changes"]}
        for o in cands:
            if o["id"] != c["id"] and not status.get(o["id"], "").startswith("dropped") and explains(menu[o["menu_id"]], fx, changes):
                status[o["id"]] = f"dropped: it also explains the changed picture of {c['id']}"
    return status


def check_change_lists(p: dict, cf: list[dict], cardv: dict, fx: dict, sk: dict, comps: list[str],
                aside: list[str] | None = None) -> list[str]:
    errs = []
    got = [c.get("id") for c in p.get("counterfactuals") or []]
    if got != [c["id"] for c in cf]:
        errs.append(f"counterfactuals must be exactly {[c['id'] for c in cf]}, in that order")
    fi = fact_index(fx)
    qby = {q["id"]: q for q in load_card_questions(cardv)}
    ed = sk.get("editing") or {}
    paired, frozen = paired_ids(ed, fx), set(ed.get("scene_invariants") or []) | set(ed.get("x_cues") or [])
    cells = grid_cells(fx)
    # every whole-picture fact that moves with y must be addressed: changed, or kept by repeating its answer
    must = sorted(f["id"] for f in fx["facts"] if f["kind"] == "whole" and usable_fact(f) and f["q"] not in set(aside or [])
                  and (f["serves"] == "target" or f["id"] in paired))
    for entry in p.get("counterfactuals") or []:
        c = next((x for x in cf if x["id"] == entry.get("id")), None)
        if not c:
            continue
        tag = entry["id"]
        steps = entry.get("steps") or []
        if not steps:
            errs.append(f"{tag}: steps are empty")
        if not isinstance(entry.get("pivot_step"), int) or not 0 <= entry["pivot_step"] < max(1, len(steps)):
            errs.append(f"{tag}: pivot_step must index a step")
        if not isinstance(entry.get("derivable"), bool):
            errs.append(f"{tag}: derivable must be true or false")
            continue
        if not entry["derivable"]:
            continue
        changes = entry.get("changes") or []
        if not changes:
            errs.append(f"{tag}: a derivable world needs changes")
        new = {}
        for ch in changes:
            f = fi.get(ch.get("fact"))
            if not usable_fact(f):
                errs.append(f"{tag}: {ch.get('fact')!r} is not a readable fact of this photograph")
                continue
            if f["serves"] not in ("target", "paired") and f["id"] not in paired:
                errs.append(f"{tag}: {f['id']} is neither a target fact nor a paired manifestation")
            if f["kind"] == "locate":
                # a feature that moves: its locate fact says which cells it moves to
                to = [c.strip().upper() for c in (ch.get("to") or "").split(",") if c.strip()]
                if not to or any(c not in cells for c in to):
                    errs.append(f"{tag}: {f['id']} is a locate fact; to lists the grid cells the thing moves to, separated by "
                                f"commas, each one of {cells[0]}..{cells[-1]}")
                kept = set(to) == set(f["answer"])
            else:
                kept = norm(ch.get("to")) == f["answer"]
                opts = [norm(o) for o in qby[f["q"]]["options"]]
                if norm(ch.get("to")) not in opts or norm(ch.get("to")) == UNCLEAR:
                    errs.append(f"{tag}: {f['id']} can only change to one of {qby[f['q']]['options'][:-1]} (never \"unclear\": "
                                "a change states what the new picture shows)")
            if f["id"] in frozen and not kept:
                errs.append(f"{tag}: {f['id']} is an invariant or an x cue and must not change")
            like = ch.get("like") or ""
            if like and not usable_fact(fi.get(like)):
                errs.append(f"{tag}: like {like!r} must name a readable fact of this photograph")
            if not ch.get("appearance") and not kept:
                errs.append(f"{tag}: {f['id']} needs its appearance")
            hits = has_word(ch.get("appearance", ""), comps + ["px", "pixel", "pixels"])
            if hits:
                errs.append(f"{tag}: {f['id']} appearance uses comparatives or pixels: {hits}")
            new[f["id"]] = norm(ch.get("to"))
        missing = [m for m in must if m not in new]
        if missing:
            errs.append(f"{tag}: whole-picture facts that serve target or are paired need an entry, changed or kept: "
                        f"{missing}")
    return errs


def grid_cells(fx: dict) -> list[str]:
    """Every cell of the original image's grid: columns lettered from A, rows numbered from 1."""
    g = fx["grid"]
    return [f"{chr(65 + c)}{r + 1}" for r in range(g["rows"]) for c in range(g["cols"])]


def load_card_questions(cardv: dict) -> list[dict]:
    return cardv.get("_questionnaire") or []


CHANGE_LISTS_PROMPT = PROMPTS / "prompt03-visual-based-derivation.md"


def change_list_slots(row: dict, cardv: dict, fx_all: dict, fx: dict, sk: dict, cf: list[dict], menu: dict,
                      comps: list[str]) -> dict:
    """The slots of the change-list call: the law, the values of x, the context sentences, the gold worlds
    left (cf), the facts of the image, the editing regions."""
    law_block = json.dumps(cardv["law"], ensure_ascii=False, indent=1)
    xv = "\n".join(f"{v['value']} | {', '.join(v.get('refs') or [])}" for v in sk["x"]["values"])
    pre = "\n".join(c["text"] for c in sk.get("context") or []) or "(none)"
    blocks = []
    for c in cf:
        m = menu[c["menu_id"]]
        blocks.append(f"id: {c['id']}\nsubtype: {m['subtype']}\nform: {m['form']}\nconstant: {c.get('constant', '')}"
                      f" (from {', '.join(c.get('refs') or []) or '-'})\npivot: {c.get('pivot', '')}\nx_star: {m.get('x_star', '')}"
                      f"\nx_star values: {json.dumps(c.get('x_star_values') or [], ensure_ascii=False)}")
    ed = sk["editing"]
    editing = (f"edit regions: {json.dumps(ed.get('edit_regions') or [])}\ninvariants: {', '.join(ed.get('scene_invariants') or [])}"
               f"\nx cues: {', '.join(ed.get('x_cues') or [])}\npaired manifestations: {', '.join(sorted(paired_ids(ed, fx_all)))}")
    qopts = {q["id"]: q.get("options") or [] for q in cardv["_questionnaire"]}
    may_change = lambda f: f["serves"] in JUDGED or f["id"] in paired_ids(ed, fx_all)  # noqa: E731
    facts = "\n".join(f"{f['id']} | {f['serves']} | {f['question']} | "
                      + (", ".join(f["answer"]) if f["kind"] == "locate" else f["answer"])
                      + ("" if not may_change(f) else " | may move to other cells" if f["kind"] == "locate"
                         else f" | {' / '.join(o for o in qopts.get(f['q'], []) if norm(o) != UNCLEAR)}")
                      for f in shown_facts(fx_all))
    return {"phenomenon": row["phenomenon"], "law_block": law_block, "x_values": xv, "preconditions": pre,
            "candidates": "\n\n".join(blocks), "facts": facts, "editing": editing, "grid": fx["grid"]["text"],
            "comparative_terms": "\n".join(comps)}


def change_list_calls(ws: Path, d: Path, row: dict, args) -> list[Call]:
    """The model call of the change lists of one image (args.original image), filled and not sent; none when the checks
    before the call leave no gold world to derive."""
    pid = args.original_image
    fx = load_facts(d, pid)
    sk = need(d / D_PRE / pid / F_DESIGN, "design")["payload"]
    chk = before_change_lists(load_card(d), sk, fx)
    if chk["death"] or not chk["cf"]:
        return []
    slots = change_list_slots(row, chk["cardv"], fx, chk["fx"], sk, chk["cf"], chk["menu"], comparative_terms())
    return [Call(f"change-lists {pid}", CHANGE_LISTS_PROMPT, "User Template", slots)]


def cmd_change_lists(args) -> None:
    """Change lists, after the selection, on the original image a person picked: the checks of before_change_lists
    again, then one call derives the change list of every gold world left, and code compares each
    with the card (decide_after_change_lists). An earlier result moves into the original image's attempts/."""
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    crec = load_card(d)
    pid = args.original_image
    fx = load_facts(d, pid)
    w = d / D_PRE / pid
    skr = need(w / F_DESIGN, "design")
    if skr.get("verdict") != "designable":
        sys.exit(f"design of {pid} is not designable; nothing to reason about")
    sk = skr["payload"]
    chk = before_change_lists(crec, sk, fx)
    cardv, death, mismatch, aside = chk["cardv"], chk["death"], chk["real_check"], chk["set_aside"]
    retire(w, F_CHANGE_LISTS)
    if death and death != "no-gold-world":          # the real check failed (a design with no gold left is written below)
        write_json(w / F_CHANGE_LISTS, {"payload": {}, "check_errors": [], "real_check": mismatch, "set_aside": aside,
                                  "verdict": "not-designable", "death": death, "demoted": {}, "context_removed": []})
        print(f"change-lists {pid}: {death}: {mismatch}")
        return
    fx_all, fx = fx, chk["fx"]
    menu, cands, status, cf = chk["menu"], chk["cands"], chk["status"], chk["cf"]
    payload, errors = {}, []
    if cf:
        comps = comparative_terms()
        slots = change_list_slots(row, cardv, fx_all, fx, sk, cf, menu, comps)
        payload, errors = ask(d, "change-lists", CHANGE_LISTS_PROMPT, slots, [original_image_path(d, pid), d / D_READ / pid / "grid.jpg"],
                              lambda p: check_change_lists(p, cf, cardv, fx_all, sk, comps, aside), original_image=pid)
    removed = []
    if not errors:
        status = decide_after_change_lists(cands, cf, menu, fx, payload.get("counterfactuals") or [], status)
        # A context sentence written only to rule out another mechanism for a gold goes when that gold does,
        # unless another gold or the scene fact that establishes x still needs it (ids, not texts).
        gone = {k for c in cands if c["id"] in status for k in c.get("blocked_by") or []}
        still = {k for c in cf if c["id"] not in status for k in c.get("blocked_by") or []}
        still.add(((sk.get("x") or {}).get("scene_fact") or {}).get("context") or "")
        removed = sorted(t for t in gone if t not in still)
    golds = [c for c in cf if c["id"] not in status]
    verdict, death = ("mechanical-unresolved", "") if errors else (
        ("not-designable", "no-gold-world") if not golds else ("designable", ""))
    write_json(w / F_CHANGE_LISTS, {"payload": payload, "check_errors": errors, "real_check": mismatch, "set_aside": aside,
                              "verdict": verdict, "death": death, "demoted": status, "context_removed": removed})
    print(f"change-lists {pid} -> {w / F_CHANGE_LISTS}  verdict={verdict} death={death!r} demoted={status} context_removed={len(removed)}")
