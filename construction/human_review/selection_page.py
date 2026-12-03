"""The page for selecting the original image: one phenomenon, one static HTML file the reviewer opens in a browser.

The page holds, in order: a note on what the reviewer is doing; a guide (what the phenomenon is, the law and the
versions of every form the card can draw, what does not count; `explanation.py`); the fixed criteria for picking;
the original images that passed the design pre-check (at most seven, in rank order, the screening sentence in
each image's title and, under it, every context sentence its design wrote); the question "which image?"; and an
optional reason, for "none of them". Nothing is asked about the content of the images and nothing about the
reviewer.

The reviewer's pick is saved by the page as `selection.json` ({"pick": <rank, 0 = none of them>,
"none_reason": ...}); `record_pick` checks it against the images shown and writes it into the phenomenon's run
folder, where `construction.b_deduction.selection.cmd_choose` reads it.
"""

from __future__ import annotations

import base64
import html
import json
import tempfile
import time
from pathlib import Path

from cosmos import forms, images
from cosmos.io import write_json
from cosmos.paths import D_PRE, D_SCREEN, F_EXP, F_CHANGE_LISTS, F_DESIGN, REOPEN

from .explanation import explanation, ids_needed

NOTE = ("What you are doing:",
        "Below are several original images of the same phenomenon.",
        "Later we will edit the image you choose to show \"what this would look like if the law were different\", "
        "so choose the one that shows the law most completely and most clearly.",
        "If none works, choose \"None of them\".")
CRITERIA = ("How to pick",
            "Go in order: an earlier point matters more than a later one.",
            "1. Clear: the phenomenon is clear and complete in the image, and the levels named under \"The law\" are all in the picture.",
            "2. Easy to change: every version under \"What the versions change\" makes sense on this image: the part to change is "
            "large enough, not hidden, not at the edge, and its surroundings are not cluttered.",
            "3. A real image: taken with a camera, not a diagram, a collage or visibly retouched.",
            "If several images work, pick the one with the simplest picture and the most prominent thing to change.",
            "",
            "None of them",
            "If no image meets point 1 or point 2, choose \"None of them\" and write one sentence on why.")
LOOK, GUIDE = "What to look for", ("What it is", "These do not count")
WHICH, NONE = "Which image shows the phenomenon best?", "None of them"
WHY = "If none works: why not? (optional, one sentence)"


def read(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def shown_original_images(d: Path) -> list[str]:
    """The original images a person is shown: those that passed the design pre-check, in ranking order."""
    from construction.b_deduction.selection import shown_original_images as shown

    return shown(d)


def unusable(d: Path) -> set[str]:
    """Images that passed the design pre-check but are not shown again: those whose change lists failed, and
    those picked before and set aside (the reopen log of the design folder)."""
    out = {pid for pid in shown_original_images(d) if (f := d / D_PRE / pid / F_CHANGE_LISTS).exists() and read(f).get("verdict") != "designable"}
    log = d.parents[1] / REOPEN
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()] if log.exists() else []
    return out | {e["original_image"] for e in rows if e.get("phen_id") == d.name and e.get("failure") == "original-image-set-aside"}


def original_image_list(d: Path) -> list[dict]:
    """The images a person may see (passed the design pre-check, less the unusable ones), in rank order, each with its
    screening sentence and the context sentences its design wrote."""
    cands = {json.loads(x)["original_image_id"][:16]: json.loads(x) for x in (d / "candidates.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()}
    rank = {r["original_image_id"][:16]: r["rank"] for r in read(d / "ranking.json")}
    left_out, out = unusable(d), []
    for pid in (x for x in shown_original_images(d) if x not in left_out):
        rec = read(d / D_SCREEN / f"{pid}.json")
        design = d / D_PRE / pid / F_DESIGN
        context = [k["text"] for k in (read(design).get("payload") or {}).get("context") or []] if design.exists() else []
        cand = cands.get(pid, rec["candidate"])
        out.append({"rank": rank[pid], "original_image_id": rec["candidate"]["original_image_id"], "file": d / "candidates" / cand["local_file"],
                    "line": rec["payload"].get("content", ""), "context": context})
    return out


def guide_blocks(d: Path) -> list[str]:
    """The guide: what the phenomenon is, the law and the versions of every form the card can draw, what does not count."""
    guide = read(d / F_EXP)["payload"]["rater_guide"]
    rec = explanation(d)
    drawable = ids_needed(d)
    return [f"{GUIDE[0]}\n{guide['what_it_is']}", forms.block(rec, [f["id"] for f in rec["forms"] if f["id"] in drawable]),
            f"{GUIDE[1]}\n{guide['does_not_count']}"]


def data_uri(path: Path) -> str:
    with tempfile.TemporaryDirectory(prefix="cosmos-selection-", ignore_cleanup_errors=True) as tmp:
        jpg = images.jpeg(path, Path(tmp) / "image.jpg", 85)
        return "data:image/jpeg;base64," + base64.b64encode(jpg.read_bytes()).decode("ascii")


def text_block(title: str, body: str) -> str:
    return f"<section><h2>{html.escape(title)}</h2><p class=\"text\">{html.escape(body)}</p></section>"


def page(d: Path) -> str:
    """The page's HTML for the phenomenon of run folder d."""
    row = read(d / "pair-row.json")
    original_images = original_image_list(d)
    parts = [text_block(LOOK, "\n\n".join(guide_blocks(d))), text_block(CRITERIA[0], "\n".join(CRITERIA[1:]))]
    for n, p in enumerate(original_images, 1):
        parts.append(f"<section><h2>Image {n}</h2><p>{html.escape(p['line'])}</p><img src=\"{data_uri(p['file'])}\" alt=\"Image {n}\">"
                     + (f"<h3>Image {n}: what the question will say about the scene</h3><p class=\"text\">{html.escape(chr(10).join(p['context']))}</p>"
                        if p["context"] else "") + "</section>")
    choices = [f"<label><input type=\"radio\" name=\"pick\" value=\"{p['rank']}\"> Image {n}</label>" for n, p in enumerate(original_images, 1)]
    choices.append(f"<label><input type=\"radio\" name=\"pick\" value=\"0\"> {NONE}</label>")
    shown = json.dumps([{"n": n, "rank": p["rank"], "original_image_id": p["original_image_id"]} for n, p in enumerate(original_images, 1)])
    title = f"{row['phenomenon']}: choose an image"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
body {{ font-family: Arial, sans-serif; max-width: 52rem; margin: 0 auto; padding: 1rem 16px 3rem; line-height: 1.5; color: #1b1b1b; background: #fff; }}
section {{ margin: 1.5rem 0; }} h2 {{ font-size: 1.1rem; margin: 0 0 .4rem; }} h3 {{ font-size: 1rem; margin: 1rem 0 .3rem; }}
.text {{ white-space: pre-wrap; }} img {{ max-width: 100%; height: auto; border: 1px solid #ccc; }}
label {{ display: block; margin: .3rem 0; }} textarea {{ width: 100%; min-height: 4rem; }}
button {{ padding: .5rem 1rem; font-size: 1rem; }} pre {{ background: #f3f3f3; padding: .6rem; overflow-x: auto; }}
</style></head><body>
<h1>{html.escape(title)}</h1>
<p class="text">{html.escape(chr(10).join(NOTE))}</p>
{chr(10).join(parts)}
<section><h2>{html.escape(WHICH)}</h2>
<form id="pick">{chr(10).join(choices)}
<p><label>{html.escape(WHY)}<textarea name="why"></textarea></label></p>
<p><button type="submit">Save the pick</button></p></form>
<pre id="out" hidden></pre></section>
<script>
const shown = {shown};
document.getElementById("pick").addEventListener("submit", function (e) {{
  e.preventDefault();
  const f = e.target, choice = f.elements["pick"].value;
  if (choice === "") {{ alert("Choose an image, or None of them."); return; }}
  const answers = {{pick: Number(choice), none_reason: f.elements["why"].value.trim(), shown: shown}};
  const text = JSON.stringify(answers, null, 1);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], {{type: "application/json"}}));
  a.download = "selection.json"; a.click();
  const out = document.getElementById("out"); out.textContent = text; out.hidden = false;
}});
</script></body></html>
"""


def write_page(d: Path, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page(d), encoding="utf-8", newline="\n")
    return out


def record_pick(d: Path, answers: dict, reviewer: str = "") -> dict:
    """Check the reviewer's answers against the images shown and write the phenomenon's selection.json."""
    ranks = {p["rank"] for p in original_image_list(d)}
    pick = int(answers.get("pick") or 0)
    if pick != 0 and pick not in ranks:
        raise SystemExit(f"{d.name}: pick {pick} is not the rank of an image shown {sorted(ranks)}")
    out = {"phenomenon": read(d / "pair-row.json")["phenomenon"], "reviewer": reviewer, "submitted": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "pick": pick, "none_reason": (answers.get("none_reason") or "").strip(), "shown": answers.get("shown") or []}
    write_json(d / "selection.json", out)
    return out
