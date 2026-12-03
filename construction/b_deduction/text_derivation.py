"""Text-based derivation: the phenomenon card.

One call reads the page of a phenomenon and writes its law (the quantity y, the variable x, the form of
y against x), the exceptions the page allows, the questionnaire about an image of it, the menu of forms
that can be drawn, and the routes by which x can be established. Code derives which menu entries may be
drawn and the death `no-gold-form`; the model never grades its own card.
"""

from __future__ import annotations

import sys
from pathlib import Path

from cosmos import config
from cosmos.io import retire, write_json
from cosmos.schema import B, S, arr, enum, obj, register
from cosmos.ask import ask, transport_failed
from cosmos.records import run_by
from cosmos.forms import F_FORMS, SUBTYPES
from cosmos.paths import F_CARD
from cosmos.vocab import reading_banned_words, stems

from .common import PROMPTS, Call, CARD_DEATHS, EXC_VOIDS, JUDGED, NULL_MAX_WORDS, OPPOSITE, Q_KINDS, Q_SERVES, SIDES, SIDE_TOKENS, UNCLEAR, X_SOURCES, X_TYPES, anchor_kept, has_word, nonempty, norm, page_text, step_dir, substring

register("phenomenon", obj({
        "verdict": enum("designable", "not-designable"), "death": enum(*CARD_DEATHS), "reason": S,
        "law": obj({
            "y": obj({"statement": S, "phrase": S}),
            "x": obj({"statement": S, "phrase": S, "type": enum(*X_TYPES), "values": arr(S)}),
            "f": obj({"statement": S, "form": enum(*F_FORMS), "support": obj({"grounded": B, "quote": S})}),
            "law_name": S, "chain": arr(obj({"law": S, "quantity": S, "step": S})), "target_observation": S,
        }),
        "exceptions": obj({"sentences": arr(S), "items": arr(obj({"id": S, "qualifier": S, "void": enum(*EXC_VOIDS),
                                                                        "counterexample": S, "cause": S}))}),
        # The questionnaire comes before the menu: the menu's predicted answers refer to its questions.
        "questionnaire": arr(obj({"id": S, "kind": enum(*Q_KINDS), "of": S, "question": S, "options": arr(S),
                                    "serves": enum(*Q_SERVES), "x_class": S, "sides": B})),
        "menu": arr(obj({
            "id": S, "subtype": enum(*SUBTYPES), "form": enum(*F_FORMS), "x_star": S, "null": S, "is_real": B,
            "hits": arr(obj({"case": S, "what": S, "cause": S, "excluded_by": S})),
            "target_present": B, "predicted": arr(obj({"q": S, "allowed": arr(S)})),
            "look": arr(obj({"q": S, "answers": arr(S)})),
        })),
        "routes": arr(obj({"id": S, "source": enum(*X_SOURCES), "how": S, "known_without_y": S, "statement_kind": S, "axis": S})),
        "values_needed": obj({"values": S, "threshold": S}),
    }))



def check_phenomenon(p: dict, x: str, page: str, banned: list[str]) -> list[str]:
    errs = []
    verdict = p.get("verdict")
    if verdict not in ("designable", "not-designable"):
        return ["verdict must be designable or not-designable"]
    if p.get("death") not in CARD_DEATHS:
        errs.append(f"death must be one of {CARD_DEATHS}")
    if verdict == "not-designable":
        if not p.get("death"):
            errs.append("a not-designable card needs a death")
        return errs
    if p.get("death"):
        errs.append("death must be empty when the verdict is designable")
    law = p.get("law") or {}
    for k in ("law.y.statement", "law.y.phrase", "law.x.statement", "law.x.phrase", "law.f.statement", "law.target_observation"):
        e = nonempty(p, k)
        if e:
            errs.append(e)
    xt = (law.get("x") or {}).get("type")
    if xt not in X_TYPES:
        errs.append("law.x.type not in the closed set")
    xvals = (law.get("x") or {}).get("values") or []
    if xt == "binary" and len(xvals) != 2:
        errs.append("a binary x lists exactly its two values in law.x.values")
    if xt != "binary" and xvals:
        errs.append("law.x.values is only for a binary x")
    ok, missing = anchor_kept(x, (law.get("x") or {}).get("phrase", ""))
    if not ok:
        errs.append(f"law.x.phrase must keep at least half of the content words of the given x; missing {missing}")
    chain = law.get("chain") or []
    if not chain or any(not (e.get("quantity") or "").strip() for e in chain):
        errs.append("law.chain needs at least one entry, the law under test first, each with the quantity it produces")
    f = law.get("f") or {}
    if f.get("form") not in F_FORMS:
        errs.append("law.f.form not in the nine forms")
    sup = f.get("support") or {}
    if sup.get("grounded") and not substring(sup.get("quote", ""), page):
        errs.append("law.f.support.quote is not an exact substring of the page text")
    ex = p.get("exceptions") or {}
    ex_sents = ex.get("sentences") or []
    if not ex_sents:
        errs.append("exceptions.sentences needs the page sentences that state how y depends on x")
    for i, s in enumerate(ex_sents):
        if not substring(s, page):
            errs.append(f"exceptions.sentences[{i}] is not an exact substring of the page text")
    items = ex.get("items") or []
    if [e.get("id") for e in items] != [f"e{i}" for i in range(1, len(items) + 1)]:
        errs.append("exception ids must run e1, e2, ... in order")
    for e in items:
        tag = f"exception {e.get('id')}"
        if e.get("void") not in EXC_VOIDS:
            errs.append(f"{tag}.void must be empty or one of {EXC_VOIDS[1:]}")
        if not (e.get("qualifier") or "").strip():
            errs.append(f"{tag}.qualifier is empty")
        if e.get("void") and (e.get("counterexample") or e.get("cause")):
            errs.append(f"{tag} is void, so it has no counterexample and no cause")
        if not e.get("void") and not e.get("counterexample"):
            errs.append(f"{tag} lets in a real case: write its counterexample")
    live = {e.get("id"): e for e in items if not e.get("void")}
    qs = p.get("questionnaire") or []
    qids = [q.get("id") for q in qs]
    if qids != [f"q{i}" for i in range(1, len(qs) + 1)]:
        errs.append("questionnaire ids must run q1, q2, ... in order")
    kinds = {q.get("id"): q.get("kind") for q in qs}
    for i, q in enumerate(qs):
        tag = f"questionnaire[{i}]"
        if q.get("kind") not in Q_KINDS:
            errs.append(f"{tag}.kind not in the closed set")
        if q.get("serves") not in Q_SERVES:
            errs.append(f"{tag}.serves not in the closed set")
        if not q.get("question"):
            errs.append(f"{tag}.question is empty")
        if q.get("kind") == "locate":
            if q.get("options"):
                errs.append(f"{tag}: a locate question has no options (it is answered with cells)")
            if q.get("serves") in ("x-value", "x-star-value") and not q.get("x_class"):
                errs.append(f"{tag}: a locate question that serves x-value or x-star-value names its x_class")
        else:
            opts = q.get("options") or []
            if len(opts) < 2 or norm(opts[-1]) != UNCLEAR:
                errs.append(f"{tag}: options need at least one answer and must end with \"unclear\"")
        if q.get("sides") and (q.get("kind") != "whole" or q.get("serves") != "target"
                               or not set(SIDES) <= {norm(o) for o in q.get("options") or []}):
            errs.append(f"{tag}: a question asked in picture sides is a whole question that serves target, with the options {SIDES}")
        if q.get("kind") == "per-cell":
            if kinds.get(q.get("of")) != "locate" or qids.index(q.get("of")) >= i:
                errs.append(f"{tag}.of must name an earlier locate question")
        elif q.get("of"):
            errs.append(f"{tag}.of is only for per-cell questions")
        hits = has_word(q.get("question", ""), banned)
        if hits:
            errs.append(f"{tag} states the law or a dependence: {hits}")
    if not any(q.get("serves") == "x-value" for q in qs):
        errs.append("no question serves x-value")
    # A picture is judged on its whole-picture questions about the target and about every paired
    # manifestation (everything in the picture that depends on the law under test changes with it):
    # where the grid cuts the feature is arbitrary, so per-cell answers locate things but never decide
    # the form.
    tq = [q["id"] for q in qs if q.get("serves") == "target" and q.get("kind") == "whole"]
    pq = [q["id"] for q in qs if q.get("serves") in JUDGED and q.get("kind") == "whole"]
    if not tq:
        errs.append("no whole question serves target")
    if not any(q.get("serves") == "target" and q.get("kind") == "locate" for q in qs):
        errs.append("no locate question serves target: the editor's regions and any move of the feature are given in its cells")
    opts_of = {q["id"]: [norm(o) for o in q.get("options") or []] + (list(SIDE_TOKENS) if q.get("sides") else [])
               for q in qs if q.get("id")}
    qby = {q["id"]: q for q in qs if q.get("id")}
    menu = p.get("menu") or []
    reals = [m for m in menu if m.get("is_real")]
    if len(reals) != 1:
        errs.append("the menu needs exactly one real entry")
    elif reals[0].get("form") != f.get("form"):
        errs.append("the real menu entry's form must equal law.f.form")
    triples, preds = set(), []
    for i, m in enumerate(menu):
        tag = f"menu[{i}]"
        if m.get("id") != f"m{i + 1}":
            errs.append(f"{tag}.id must be m{i + 1}")
        if m.get("subtype") not in SUBTYPES or m.get("form") not in F_FORMS:
            errs.append(f"{tag}: subtype or form not in the closed set")
        if m.get("is_real") and m.get("subtype") != "none":
            errs.append(f"{tag}: the real entry has subtype none")
        if m.get("subtype") == "swap-variable" and not m.get("x_star"):
            errs.append(f"{tag}: a swap-variable entry needs x_star")
        if (m.get("subtype") == "switch-off") != bool((m.get("null") or "").strip()):
            errs.append(f"{tag}: a switch-off entry writes its null value in null, and no other entry does")
        # the phrase fills a form option, whose four statements must stay about the same length
        if len((m.get("null") or "").split()) > NULL_MAX_WORDS:
            errs.append(f"{tag}.null is a short phrase of at most {NULL_MAX_WORDS} words")
        if m.get("subtype") == "peak" and xt != "continuous":
            errs.append(f"{tag}: a peak entry needs a continuous x")
        t = (m.get("form"), m.get("subtype") == "switch-off", norm(m.get("x_star")))
        if t in triples:
            errs.append(f"{tag}: two menu entries share the same form")
        triples.add(t)
        if m.get("is_real") and m.get("hits"):
            errs.append(f"{tag}: the real entry matches no other real case; its hits are empty")
        for j, h in enumerate(m.get("hits") or [] if not m.get("is_real") else []):
            htag = f"{tag}.hits[{j}]"
            if h.get("case") != "mechanism" and h.get("case") not in live:
                errs.append(f"{htag}.case must be \"mechanism\" or the id of an exception that is not void {sorted(live)}")
            if not h.get("what"):
                errs.append(f"{htag}: what is required (which real case the picture matches)")
            if hit_cause(p, h) and not h.get("excluded_by"):
                errs.append(f"{htag}: a named cause needs excluded_by (the condition of the scene that rules it out)")
        pred = {e.get("q"): [norm(a) for a in e.get("allowed") or []] for e in m.get("predicted") or []}
        if set(pred) != set(pq) or len(pred) != len(m.get("predicted") or []):
            errs.append(f"{tag}.predicted must have exactly one entry per whole question that serves target or paired {pq}")
        for q, al in pred.items():
            if not al or len(set(al)) != len(al):
                errs.append(f"{tag}.predicted for {q} needs a non-empty list of distinct answers")
            elif q in opts_of and any(a == UNCLEAR or a not in opts_of[q] for a in al):
                errs.append(f"{tag}.predicted for {q} may allow only that question's options, never \"unclear\"")
        preds.append(tuple(sorted((q, tuple(sorted(al))) for q, al in pred.items() if q in tq)))
        look = m.get("look") or []
        if not m.get("is_real") and look:
            errs.append(f"{tag}.look is only for the real entry")
        if m.get("is_real") and not look:
            errs.append(f"{tag}.look needs at least one whole question that serves target")
        for e in look if m.get("is_real") else []:
            q, ans = e.get("q"), [norm(a) for a in e.get("answers") or []]
            if qby.get(q, {}).get("kind") != "whole" or qby[q].get("serves") != "target":
                errs.append(f"{tag}.look: {q} is not a whole question that serves target")
                continue
            if not ans or any(a not in pred.get(q, []) for a in ans):
                errs.append(f"{tag}.look for {q} must be a non-empty part of the real entry's allowed answers {pred.get(q)}")
            elif len(set(ans)) >= len([o for o in opts_of[q] if o != UNCLEAR and o not in SIDE_TOKENS]):
                errs.append(f"{tag}.look for {q} lists every answer and so requires nothing of the photograph")
    if len(set(preds)) != len(preds):
        errs.append("two menu entries allow identical answers on the target questions; a picture cannot tell them apart")
    if any(m.get("subtype") == "swap-variable" for m in menu) and not any(
            q.get("kind") == "locate" and q.get("serves") == "x-star-value" for q in qs):
        errs.append("the menu has a swap-variable entry: at least one locate question serves x-star-value")
    routes = p.get("routes") or []
    if not routes:
        errs.append("routes needs at least one entry")
    for i, r in enumerate(routes):
        tag = f"routes[{i}]"
        if r.get("id") != f"r{i + 1}":
            errs.append(f"{tag}.id must be r{i + 1}")
        if r.get("source") not in X_SOURCES:
            errs.append(f"{tag}.source not in the closed set")
        if not r.get("known_without_y") or not r.get("how"):
            errs.append(f"{tag}: how and known_without_y are required")
        if r.get("source") == "context" and (not r.get("statement_kind") or not r.get("axis")):
            errs.append(f"{tag}: a context route needs statement_kind and axis")
        hits = has_word(" ".join(str(r.get(k, "")) for k in ("how", "known_without_y", "axis")), banned)
        if hits:
            errs.append(f"{tag} states the law or a dependence (routes are shown to photograph screeners): {hits}")
    vn = p.get("values_needed") or {}
    if not vn.get("values"):
        errs.append("values_needed.values is empty")
    hits = has_word(f"{vn.get('values', '')} {vn.get('threshold', '')}", banned)
    if hits:
        errs.append(f"values_needed states the law or a dependence (it is shown to photograph screeners): {hits}")
    names = [n for n in [law.get("law_name", "")] if n]
    for i, q in enumerate(qs):
        hits = has_word(q.get("question", ""), names)
        if hits:
            errs.append(f"questionnaire[{i}] names a law: {hits}")
    return errs


def allowed(m: dict) -> dict[str, set[str]]:
    """A menu entry's allowed answers per question it predicts (the whole questions about the target and
    about every paired manifestation),
    normalised."""
    return {e["q"]: {norm(a) for a in e.get("allowed") or []} for e in m.get("predicted") or []}


def hit_cause(p: dict, h: dict) -> str:
    """The cause of one real case a menu entry matches: an exception's own cause when the case names
    one (the entry's copy is not used), else the cause written with the case."""
    ex = {e.get("id"): e for e in (p.get("exceptions") or {}).get("items") or []}
    case = (h.get("case") or "").strip()
    return ((ex[case].get("cause") if case in ex else h.get("cause")) or "").strip()


def derive_card(p: dict) -> dict:
    """What the card's answers imply, computed here and never written by the model: which menu
    entries may be drawn, how many context sentences each needs (one per real case with a nameable
    cause), and the death no-gold-form."""
    menu = p.get("menu") or []
    real_allowed = allowed(next((m for m in menu if m.get("is_real")), {}))  # a not-designable card has no menu
    on_target = {q.get("id") for q in p.get("questionnaire") or [] if q.get("serves") == "target"}
    out_menu = {}
    for m in menu:
        if m.get("is_real"):
            out_menu[m["id"]] = {"eligible": True, "needs_exclusion": 0, "why": "the real law"}
            continue
        why = []
        caused = [h for h in m.get("hits") or [] if hit_cause(p, h)]
        uncaused = [h for h in m.get("hits") or [] if not hit_cause(p, h)]
        if uncaused:
            why.append(f"a real case with no nameable cause makes the same picture ({'; '.join(h.get('what', '') for h in uncaused)}): "
                       "no context sentence can rule it out")
        if all(al <= real_allowed.get(q, set()) for q, al in allowed(m).items() if q in on_target):
            why.append("the real form allows every answer it allows: no picture of it breaks the real law")
        if m.get("target_present") is False:
            why.append("the target observation disappears: distractor only")
        out_menu[m["id"]] = {"eligible": not why, "needs_exclusion": len(caused),
                             "why": "; ".join(why) or ("real cases make the same picture: drawn only with one context sentence "
                                                        "ruling out each cause: " + "; ".join(f"{h.get('what', '')} ({hit_cause(p, h)})"
                                                                                               for h in caused) if caused else "eligible")}
    death = ""
    if p.get("verdict") == "designable" and not any(
            v["eligible"] for mid, v in out_menu.items() if not next(m for m in menu if m["id"] == mid).get("is_real")):
        death = "no-gold-form"
    return {"menu": out_menu, "death": death}


def card_for_design(rec: dict) -> dict:
    """The frozen card as the original-image-level steps see it: eligibility merged into the menu, no
    exceptions (the menu carries what each entry matches) and no questionnaire (its questions come
    with the facts)."""
    p, dv = rec["payload"], rec["derived"]
    menu = [{**m, "hits": [{**h, "cause": hit_cause(p, h)} for h in m.get("hits") or []], "eligible": dv["menu"][m["id"]]["eligible"],
             "needs_exclusion": dv["menu"][m["id"]]["needs_exclusion"], "eligibility_note": dv["menu"][m["id"]]["why"]}
            for m in p["menu"]]
    return {"law": p["law"], "menu": menu, "routes": p["routes"], "values_needed": p["values_needed"],
            "sided_questions": [q["id"] for q in p.get("questionnaire") or [] if q.get("sides")]}


def orient(cardv: dict, high_side: str) -> dict:
    """The card with "high-x side" and "low-x side" in its answers turned into the sides of the
    picture the original image's design gives."""
    if high_side not in OPPOSITE:
        return cardv
    sub = {"high-x side": high_side, "low-x side": OPPOSITE[high_side]}

    def turn(entries: list[dict], key: str) -> list[dict]:
        return [{**e, key: [sub.get(norm(a), a) for a in e.get(key) or []]} for e in entries]

    menu = [{**m, "predicted": turn(m.get("predicted") or [], "allowed"), "look": turn(m.get("look") or [], "answers")}
            for m in cardv["menu"]]
    return {**cardv, "menu": menu}




CARD_PROMPT = PROMPTS / "prompt01-text-based-derivation.md"


def card_slots(row: dict, page: str, banned: list[str]) -> dict:
    return {"phenomenon": row["phenomenon"], "defining_feature": row["defining_feature"], "variable": row["variable"],
            "variable_quote": row["variable_quote"], "page_text": page, **stems(), "reading_law_phrases": "\n".join(banned)}


def card_calls(ws: Path, d: Path, row: dict, args=None) -> list[Call]:
    """The model call of the phenomenon card, filled and not sent."""
    return [Call("card", CARD_PROMPT, "User Template", card_slots(row, page_text(ws, row["source_url"]), reading_banned_words()))]


def cmd_card(args) -> None:
    ws = config.workspace()
    row, d = step_dir(ws, args.phen)
    page = page_text(ws, row["source_url"])
    banned = reading_banned_words()
    payload, errors = ask(d, "phenomenon", CARD_PROMPT, card_slots(row, page, banned), [],
                          lambda p: check_phenomenon(p, row["variable"], page, banned))
    if transport_failed(errors):
        sys.exit(f"phenomenon card: {errors[0][:300]}; nothing written")
    derived = derive_card(payload) if not errors else {"menu": {}, "death": ""}
    death = payload.get("death", "") or derived["death"]
    verdict = "designable" if payload.get("verdict") == "designable" and not derived["death"] and not errors else (
        "mechanical-unresolved" if errors else "not-designable")
    retire(d, "pair-row.json", F_CARD)
    write_json(d / "pair-row.json", row)
    write_json(d / F_CARD, {"payload": payload, "check_errors": errors, "derived": derived, "verdict": verdict, "death": death,
                            "run_by": run_by()})
    print(f"phenomenon card -> {d / F_CARD}  verdict={verdict} death={death!r}")
