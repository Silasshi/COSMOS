"""The multi-turn setting: a model given the questions as the people of the human study were.

One conversation per pair (a phenomenon's real image and one of its counterfactual images), one turn per page, in the
order the pair is shown:

  turn 1     the first page: the image shown first, the opening lines, the phenomenon's name and its one-line
             definition, and "Do you know this phenomenon?" with two answers as options A and B
  turns 2-4  the first image's Anomaly, Law and Form questions, one a turn
  turns 5-7  the same for the second image

Each turn sends that page's image and text. A question turn's text is the page's title ("Image 1, question 1 of 3") and
then the text of the main setting on that image, byte for byte. Turn 1's reply format is the main setting's, word for
word. The earlier turns are carried as the model's whole visible reply (answer and explanation); its reasoning is not
sent back. A model that answers B on turn 1 (does not know the phenomenon) stops there, and the pair is not counted
for it. Everything else as in the main setting: high effort, no system prompt, the image first and the text after it
in each user message.

A record is <root>/records/multi-turn/<model>/<pair id>/turn-<k>.json. A turn cut off at the cap is asked again with
twice the cap.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cosmos import config, mdblocks, scoring
from cosmos.errors import TransportError
from cosmos.io import iso, read_json, read_json_or_none, sha256_text, write_json
from cosmos.providers import anthropic_api, openai_api, openrouter
from cosmos.release import load_packages, real_candidate

from .. import models as M
from .. import units as U
from . import cells as C

PAGES = U.frozen_strings(U.MULTI_TURN_FILE)
TAIL_SEP = "\n\nRespond in exactly this format"
TURNS = 7


def conversation(pkg: dict, card: dict, pair: dict) -> list[dict]:
    """The seven turns of one pair. pair: {"id", "phen_id", "candidate_id" (the counterfactual image), "first_image"
    ("real" or "counterfactual"), and optionally "page1_image" (which image the first page shows; default the one
    answered first)}."""
    real, cf = real_candidate(pkg), pair["candidate_id"]
    order = (real, cf) if pair["first_image"] == "real" else (cf, real)
    images = U.live_images(pkg)
    tails = {pkg["text"][q][pkg["text"][q].index(TAIL_SEP):] for q in scoring.QUESTIONS}
    if len(tails) != 1:
        raise SystemExit(f"{pkg['phenomenon_name_id']}: the questions end in different reply formats")
    feature = card["pair"]["defining_feature"]
    first = mdblocks.fill(PAGES["FIRST-PAGE"], {"NAME": card["pair"]["phenomenon"], "FEATURE": feature[0].upper() + feature[1:]},
                          where="first page") + tails.pop()
    page1 = {"real": real, "counterfactual": cf}.get(pair.get("page1_image", ""), order[0])
    turns = [{"turn": 1, "page": "first page", "candidate_id": page1, "image": images[page1], "text": first}]
    for n, c in enumerate(order, start=1):
        for k, q in enumerate(scoring.QUESTIONS, start=1):
            title = mdblocks.fill(PAGES["PAGE-TITLE"], {"N": str(n), "K": str(k)}, where="page title")
            turns.append({"turn": len(turns) + 1, "page": title, "candidate_id": c, "question": q,
                          "image": images[c], "text": f"{title}\n\n{pkg['text'][q]}"})
    return turns


def record_path(root: Path, model: str, pair_id: str, k: int) -> Path:
    return root / "records" / "multi-turn" / model / pair_id / f"turn-{k}.json"


def usable(rec: dict | None) -> bool:
    return bool(rec) and not rec.get("error") and rec.get("stop_reason") != "max_tokens" \
        and rec.get("finish_reason") not in ("length", "error") and bool(rec.get("output_text"))


def state(root: Path, model: str, pair_id: str) -> tuple[int | None, list[dict]]:
    """The next turn to ask (None: the conversation is over) and the usable records before it."""
    done = []
    for k in range(1, TURNS + 1):
        rec = read_json_or_none(record_path(root, model, pair_id, k))
        if not usable(rec):
            return k, done
        done.append(rec)
        if k == 1 and scoring.letter_of(rec["output_text"]) == "B":      # does not know the phenomenon: stops
            return None, done
    return None, done


def cap_for(root: Path, model: str, pair_id: str, k: int) -> int:
    rec = read_json_or_none(record_path(root, model, pair_id, k)) or {}
    cut = rec.get("stop_reason") == "max_tokens" or rec.get("finish_reason") == "length"
    return 2 * rec.get("max_output_tokens", M.MAX_OUTPUT) if cut else M.MAX_OUTPUT


def converse(channel: str, identifier: str, effort: str, host: str, turns: list[dict], k: int, done: list[dict],
             images: list[tuple[str, str]], cap: int) -> dict:
    """One call of turn k: every earlier turn's image and text with the model's visible reply, then turn k's.
    images: (media type, base64) of the image of each turn up to k."""
    if channel == "anthropic":
        msgs = []
        for j in range(k):
            m, b = images[j]
            msgs.append({"role": "user", "content": [{"type": "image", "source": {"type": "base64", "media_type": m, "data": b}},
                                                     {"type": "text", "text": turns[j]["text"]}]})
            if j < k - 1:
                msgs.append({"role": "assistant", "content": done[j]["output_text"]})
        params = anthropic_api.params(M.SYSTEM, "", [], identifier, effort, cap)
        params["messages"] = msgs
        with anthropic_api.client().messages.stream(**params) as s:
            msg = s.get_final_message()
        return anthropic_api.read_message(msg, identifier, batch=False)
    if channel == "openai":
        msgs = []
        for j in range(k):
            m, b = images[j]
            msgs.append({"role": "user", "content": [{"type": "input_image", "image_url": f"data:{m};base64,{b}", "detail": openai_api.DETAIL},
                                                     {"type": "input_text", "text": turns[j]["text"]}]})
            if j < k - 1:
                msgs.append({"role": "assistant", "content": [{"type": "output_text", "text": done[j]["output_text"]}]})
        body = {"model": identifier, "input": msgs, "reasoning": {"effort": effort, "summary": "auto"}, "max_output_tokens": cap}
        return openai_api.read_response(openai_api.post(body), identifier, batch=False)
    import httpx

    key = config.secret("OPENROUTER_API_KEY")
    if not key:
        raise TransportError("OPENROUTER_API_KEY is not set in the environment")
    msgs = []
    for j in range(k):
        m, b = images[j]
        msgs.append({"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:{m};base64,{b}"}},
                                                 {"type": "text", "text": turns[j]["text"]}]})
        if j < k - 1:
            msgs.append({"role": "assistant", "content": done[j]["output_text"]})
    body = {"model": identifier, "messages": msgs, "max_tokens": cap, "usage": {"include": True},
            "provider": {"allow_fallbacks": False, "require_parameters": True, **({"only": [host]} if host else {})},
            "reasoning": {"effort": effort} if effort else {"enabled": True}}
    try:
        r = httpx.post(openrouter.URL, json=body, timeout=900, headers={"Authorization": f"Bearer {key}", "X-Title": "COSMOS"})
    except httpx.HTTPError as exc:
        raise TransportError(f"openrouter request failed: {exc!r}")
    if r.status_code != 200:
        raise TransportError(f"openrouter HTTP {r.status_code}: {r.text[:800]}")
    data = r.json()
    choice = (data.get("choices") or [{}])[0]
    usage = data.get("usage") or {}
    return {"text": (choice.get("message") or {}).get("content") or "", "finish_reason": choice.get("finish_reason") or "",
            "model_actual": data.get("model", ""), "response_id": data.get("id", ""), "usage": usage,
            "cost_usd": float(usage.get("cost") or 0.0), "billing": "openrouter"}


def ask_turn(ws: Path, root: Path, model: str, channel: str, pkg: dict, card: dict, pair: dict) -> bool:
    """The conversation's next turn, one call; False when it is over or the call failed (asked again next time)."""
    k, done = state(root, model, pair["id"])
    if k is None:
        return False
    channel, identifier = M.endpoint(model, channel)
    host = M.MODELS[model]["host"] if channel == "openrouter" else ""
    turns = conversation(pkg, card, pair)
    cap = cap_for(root, model, pair["id"], k)
    from cosmos.images import images_b64
    paths, sent = zip(*(U.jpeg_copy(ws, t["image"], root) for t in turns[:k]))
    base = {"setting": "multi-turn", "model_key": model, "channel": channel, "model": identifier, "effort": M.effort_of(model),
            "pair_id": pair["id"], "phen_id": pkg["phen_id"], "phenomenon_name_id": pkg["phenomenon_name_id"], "turn": k, "page": turns[k - 1]["page"],
            "candidate_id": turns[k - 1]["candidate_id"], "question": turns[k - 1].get("question", "know"),
            "image": {**turns[k - 1]["image"], **sent[k - 1]}, "user_text": turns[k - 1]["text"],
            "text_sha256": sha256_text(turns[k - 1]["text"]), "carried": "the model's whole visible reply of each earlier turn, no reasoning",
            "system_prompt": M.SYSTEM, "max_output_tokens": cap, "code_version": config.commit()}
    t0 = time.time()
    try:
        res = converse(channel, identifier, M.effort_of(model), host, turns, k, done, images_b64(list(paths)), cap)
        rec = {**base, "error": "", **{x: v for x, v in res.items() if x != "text"}, "output_text": res["text"]}
    except TransportError as exc:
        rec = {**base, "error": str(exc)[:2000], "output_text": ""}
    rec["started"], rec["seconds"] = iso(t0), round(time.time() - t0, 1)
    path = record_path(root, model, pair["id"], k)
    if path.exists() and not (read_json_or_none(path) or {}).get("error"):
        path.rename(path.with_suffix(f".earlier-{int(t0)}.json"))
    write_json(path, rec)
    return usable(rec)


def cmd_run(ws: Path, root: Path, manifest_path: Path, model: str, pairs_file: Path | None, channel: str = "", workers: int = 4) -> None:
    """Every conversation of the pairs named, turn by turn, the conversations side by side, until each is over or a call fails
    (run again to ask the turns that failed)."""
    if pairs_file is None:
        raise SystemExit("multi-turn needs --pairs, a JSON list of {id, phen_id, candidate_id, first_image}")
    pairs = read_json(pairs_file)
    check = read_json(U.check_file(ws, root, manifest_path))
    pkgs = load_packages(ws, check)

    def one(pair: dict) -> None:
        pkg, card = pkgs[pair["phen_id"]], C.load_card(ws, pair["phen_id"])
        while ask_turn(ws, root, model, channel, pkg, card, pair):
            pass

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        list(pool.map(one, pairs))
    over = sum(state(root, model, p["id"])[0] is None for p in pairs)
    print(f"{model}: {over}/{len(pairs)} conversations over", flush=True)
