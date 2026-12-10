"""Question design against records of the released phenomena: the package assembled from the stored inputs is the
stored 07-phenomenon.json, and the text of each model call is the text of the stored call record.

Some fields of the stored package cannot be reproduced from the files stored here: the time it was assembled
(`assembled`), and the hashes of inputs that were redacted before they were stored (`review.sha256`, and in
`identity` the hashes of the design record, the distractor and the option files); and the names, versions and
hashes of the prompt files it was built from (`identity.files`). They are taken from the stored package, and
everything else must be equal byte for byte. With them put back, the package's hash is the hash its release row
records. The option order, the letters and the correct answers of the three stored packages, and the texts of
phen-00115 and phen-00099, are those of the released packages."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from construction.d_questions import assembly, common as c, distractors, options
from cosmos.prompts import load_prompt

GOLDEN = Path(__file__).parent / "golden" / "d"
PHENOMENA = ["phen-03486", "phen-00115", "phen-00099"]


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    # The accepted images are placeholders here: their hashes are those of the stored images.
    monkeypatch.setattr(c, "image_on_disk", lambda path, sha: path.exists())

    def make(phen: str) -> Path:
        ws = tmp_path / phen
        shutil.copytree(GOLDEN / phen, ws, ignore=shutil.ignore_patterns("07-phenomenon.json", "release-row.json", "calls"))
        review = json.loads((ws / "image-construction" / "runs" / phen / "03-review.json").read_text(encoding="utf-8"))
        for v in review["variants"]:
            f = ws / "image-construction" / "runs" / phen / v["image"]["file"]
            f.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (8, 8)).save(f, "PNG")
        return ws
    return make


@pytest.mark.parametrize("phen", PHENOMENA)
def test_the_assembled_package_is_the_released_one(workspace, phen):
    ws = workspace(phen)
    rec = assembly.cmd_assemble(ws, phen)
    stored_text = (GOLDEN / phen / "question-design" / "runs" / phen / "07-phenomenon.json").read_text(encoding="utf-8")
    stored = json.loads(stored_text)
    assert rec["state"] == "assembled" and stored["state"] == "assembled"
    rec["assembled"] = stored["assembled"]
    rec["review"]["sha256"] = stored["review"]["sha256"]
    for key in ("files", "card_sha256", "distractors_sha256", "options_sha256"):
        rec["identity"][key] = stored["identity"][key]
    text = json.dumps(rec, ensure_ascii=False, indent=1)
    assert text == stored_text
    row = json.loads((GOLDEN / phen / "release-row.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == row["package_sha256"]
    assert hashlib.sha256(stored_text.encode("utf-8")).hexdigest() == row["package_sha256"]


@pytest.mark.parametrize("phen", ["phen-03486", "phen-00099"])
def test_the_text_of_each_call_is_the_stored_call_text(workspace, monkeypatch, phen):
    ws = workspace(phen)
    runs = ws / "question-design" / "runs" / phen
    stored = {"distractors-context": json.loads((runs / "05-distractors-and-context.json").read_text(encoding="utf-8"))["payload"],
              "option-writing": json.loads((runs / "06-option-writing.json").read_text(encoding="utf-8"))["payload"]}
    sent = {}

    def fake_ask(step_dir, step, prompt_file, slots, images, check, **kw):
        sent[step] = load_prompt(prompt_file).fill(**slots)
        return stored[step], []
    monkeypatch.setattr(distractors.ask_mod, "ask", fake_ask)
    monkeypatch.setattr(options.ask_mod, "ask", fake_ask)
    distractors.cmd_distractors(ws, phen, redo=True)
    options.cmd_options(ws, phen, redo=True)
    for step in stored:
        assert sent[step] == (GOLDEN / phen / "calls" / f"{step}.txt").read_text(encoding="utf-8")
