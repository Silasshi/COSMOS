"""Builders shared by the step c tests: a small scene card, a writer reply, a drawn run folder, the
image endpoint faked, and the stored rainbow records the golden tests read."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import shutil
import threading
from pathlib import Path

from cosmos.io import write_json
from cosmos.providers import openai_api
from construction.c_generation import editing, instruction as ins

GOLDEN = Path(__file__).parent / "golden" / "c"
PHEN = "phen-03486"


def golden_ws(tmp_path: Path) -> Path:
    """A copy of the stored rainbow records as a workspace."""
    ws = tmp_path / "ws"
    shutil.copytree(GOLDEN / "ws", ws)
    return ws


def stored_text(name: str) -> str:
    """The user text of a stored model call."""
    return json.loads((GOLDEN / "calls" / f"{name}.json").read_text(encoding="utf-8"))["user_text"]


def card():
    facts = [
        {"id": "q1", "q": "q1", "kind": "locate", "question": "Which cells hold the flames?", "answer": ["E1", "F1"]},
        {"id": "q4", "q": "q4", "kind": "whole", "question": "What colour is the flame?", "answer": "yellow"},
        {"id": "q5", "q": "q5", "kind": "whole", "question": "Is there smoke?", "answer": "above none"},
        {"id": "q7@E1", "q": "q7", "cell": "E1", "kind": "per-cell", "question": "Colour in this cell?", "answer": "yellow"},
        {"id": "q9", "q": "q9", "kind": "whole", "question": "Where does the flame come from?", "answer": "a wick"},
    ]
    return {"original_image": {"reading": {"facts": facts, "grid": {"cols": 8, "rows": 5, "text": "8 columns ..."}}},
            "phenomenon": {"law": {"law_name": "Flame emission (soot)", "chain": [{"law": "Planck's law (thermal emission)"}],
                                   "target_observation": "the colour of the flames"}},
            "editing": {"edit_regions": [{"of": "q1", "cells": ["E1", "F1"]}], "scene_invariants": ["q9"], "x_cues": ["q1"], "paired": []},
            "candidates": [
                {"id": "c2", "role": "gold", "status": "candidate", "is_real": False, "subtype": "switch-off",
                 "changes": [{"fact": "q4", "to": "blue", "appearance": "Each flame is a slim blue tongue.", "like": "q9"},
                             {"fact": "q5", "to": "above none", "appearance": ""},
                             {"fact": "q7@E1", "to": "blue", "appearance": "The tip in E1 is blue."}]},
                {"id": "c1", "role": "gold", "status": "candidate", "is_real": True, "subtype": "none", "changes": [],
                 "reason": "This is the real law: yellow flames over the oil."},
                {"id": "c3", "role": "distractor", "status": "candidate", "is_real": False, "subtype": "flatten", "changes": []},
            ]}


def payload(c1="Each flame is a yellow tongue with a blue base.", c2="Each flame is a slim blue tongue.", pres="The clay lamps and the wicks."):
    return {"versions": [{"id": "c1", "sentences": [{"fact": "q4", "text": c1}], "review_line": "Same as the original image."},
                         {"id": "c2", "sentences": [{"fact": "q4", "text": c2}], "review_line": "Blue flames, no yellow."}],
            "preserve": pres}


def check():
    fz = ins.frozen()
    words = fz["negation"] + fz["status"] + ["wider", "darker"] + ["real", "modified"] + ins.law_names(card())
    return ins.writer_check(card(), ["q4"], words)


def edit_run(ws: Path, phen: str = "phen-1", size=(32, 16)) -> Path:
    """A run folder ready to draw: the writer's reply (payload()), a real version of one image and a
    counterfactual one of two with their assembled strings, the working base, and the writer's call
    record in calls/ beside where the edit records go."""
    from PIL import Image
    d = ins.run_dir(ws, phen)
    Image.new("RGB", size).save(d / "working-base.png")
    write_json(d / "02-base.json", {"working_size": list(size), "working_base": "working-base.png"})
    variants = [{"candidate_id": "c1", "is_real": True, "images": 1}, {"candidate_id": "c2", "is_real": False, "images": 2}]
    for v in variants:
        v["sent"] = ins.sent_for(ins.frozen(), v, payload())
        v["sent_sha256"] = hashlib.sha256(v["sent"].encode("utf-8")).hexdigest()
    write_json(d / "01-editing-instructions.json", {"prompt_file_sha256": ins.sha256_file(ins.PROMPT_FILE), "prompt_version": "v",
                                            "check_errors": [], "payload": payload(), "variants": variants})
    write_json(d / "calls" / "editing-instruction-20261003T000000Z-abc123-a1.json",
               {"step": "editing-instruction", "model": "claude-opus-5-5", "cost_usd": 0.05})
    return d


USAGE = {"input_tokens": 1011, "input_tokens_details": {"image_tokens": 950, "text_tokens": 61},
         "output_tokens": 1137, "output_tokens_details": {"image_tokens": 1137, "text_tokens": 0}}
USAGE_USD = (61 * 5 + 950 * 8 + 1137 * 30) / 1e6       # 0.042015 at the published rates


class FakeOpenAI:
    """The image-editing endpoint: the first call answers 500 once, every other call returns one image of
    `size` with the token usage of a high-quality 1200x800 edit; `sent` keeps each form."""

    class Resp:
        def __init__(self, status, body, rid=""):
            self.status_code, self._body, self.text = status, body, json.dumps(body)
            self.headers = {"content-type": "application/json", "x-request-id": rid}

        def json(self):
            return self._body

    def __init__(self, size):
        self.size, self.n, self.lock, self.sent = size, 0, threading.Lock(), []

    def images_edit(self, form, base_png, timeout_s=900.0):
        from PIL import Image
        with self.lock:
            self.n += 1
            n = self.n
            self.sent.append(form)
        if n == 1:
            return self.Resp(500, {"error": {"message": "upstream error"}}, rid="req-0")
        buf = io.BytesIO()
        Image.new("RGB", self.size).save(buf, "PNG")
        return self.Resp(200, {"data": [{"b64_json": base64.b64encode(buf.getvalue()).decode()}], "usage": USAGE}, rid=f"req-{n}")


def install_openai(monkeypatch, size):
    fake = FakeOpenAI(size)
    monkeypatch.setattr(openai_api, "images_edit", fake.images_edit)
    monkeypatch.setattr(editing.time, "sleep", lambda s: None)
    return fake
