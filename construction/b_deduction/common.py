"""Settings, constants and helpers shared by the deduction steps: the step models and efforts, the
thresholds of screening and of the pre-check, the machine-check helpers and the run folder of a phenomenon.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.parse
from pathlib import Path
from typing import NamedTuple

from cosmos import ask as ask_module
from cosmos.canonical import canonical
from cosmos.io import need, read_json
from cosmos.paths import PROMPTS_ROOT, F_CARD, Workspace
from cosmos.prompts import load_prompt
from cosmos.vocab import CHECK_VOCAB_FILE, vocab_list
from cosmos.wiki import WikiClient

PROMPTS = PROMPTS_ROOT / "construction" / "b_deduction"


class Call(NamedTuple):
    """One model call of a step as the step would send it: its label, prompt file, template and slots."""

    label: str
    prompt_file: Path
    template: str
    slots: dict

    def user_text(self) -> str:
        """The text of the user message: the template filled with the slots."""
        return load_prompt(self.prompt_file, self.template).fill(**self.slots)


# One model for every step unless STEP_MODEL names another; STEP_EFFORT sets how much the model
# thinks at each step. Screening, the step with by far the most calls, runs on a cheaper model; it
# only decides which original images go on to be read and designed. The screening call's channel,
# model, effort and image size are one setting (SCREEN), and so are the design step's model and
# effort (DESIGN). Reading uses two model providers (READER_PAIRS).
MODEL = "claude-opus-5-5"
# One call per candidate image. long_side: the screening call is sent the image scaled down to this
# longer side, which on Claude cuts the tokens written to the cache by about a quarter; None sends the
# stored candidate. The stored copy, reading and the design keep the stored size either way.
SCREEN = {"channel": "anthropic", "model": "claude-sonnet-5-5", "effort": "low", "long_side": 1024}
DESIGN = {"model": MODEL, "effort": "high"}   # the design of an original image, run on every image before it is selected
STEP_MODEL = {"screen": SCREEN["model"], "design": DESIGN["model"]}
STEP_EFFORT = {
    "phenomenon": "high",  # the phenomenon card, once per phenomenon
    "expect": "medium",    # what images of the phenomenon look like
    "screen": SCREEN["effort"],   # many calls; reading and the design pre-check follow
    "design": DESIGN["effort"],
    "change-lists": "high",      # change lists drive the image edits; the selected image only
}
# The model and effort of a step, for `cosmos.ask`.
ask_module.STEP_MODEL.update(STEP_MODEL)
ask_module.STEP_EFFORT.update(STEP_EFFORT)
# The two readers of an image: one per model provider, blind to each other; an answer is a fact only
# when both give it. Every image of a phenomenon is read by one pair (reader_pair): Claude with GPT.
CLAUDE_READER = {"id": "claude", "channel": "anthropic", "model": "claude-sonnet-5-5", "effort": "medium"}
GPT_READER = {"id": "gpt", "channel": "openai", "model": "gpt-6-luna", "effort": "max"}
READER_PAIRS = {"claude+gpt": (CLAUDE_READER, GPT_READER)}
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
ENWIKI_API = "https://en.wikipedia.org/w/api.php"
THUMB_WIDTH = 1600
MIN_LONG_SIDE = 800          # candidates below this are page thumbnails, not images
POOL_SHARES = {"page": 0.2, "openverse": 0.15, "inaturalist": 0.15, "nasa": 0.15}  # of --limit; Commons categories + search get the rest
# Other-language editions whose article on the same phenomenon lends its images to the page's own
# share, in this order, the first MAX_OTHER_WIKIS that have one.
OTHER_WIKIS = ("de", "fr", "es", "ja", "ru", "it", "pt", "pl", "nl", "uk", "sv", "fa", "ar", "ko", "cs")
MAX_OTHER_WIKIS = 10
NEAR_DUP_HAMMING = 30        # 16x16 difference-hash distance (of 256 bits) at or below which two images are one
PRECHECK_TARGET = 7          # read, design and check images in ranking order until this many pass the checks before selection
UNSURE_TRIES = 7             # of the images with an unsure mark, the pre-check tries at most this many per phenomenon
PRUNE_AFTER = 3              # a query whose first this-many candidates all show something else is screened no further
ORIGINAL_IMAGE_BATCH, ORIGINAL_IMAGE_CAP = 40, 120  # candidates are fetched a batch at a time, up to the cap
EXIT_UNREACHABLE = 3         # fetch: an image source could not be reached at all; the pool is not screened
EXIT_UNSCREENED = 4          # screen: some images have no screening because their calls failed outside the model
CROP_CELLS_PER_CALL = 10     # per-cell questions: at most this many cells (crops) per call


CARD_DEATHS = ("", "no-variable", "x-unestablishable")
ORIGINAL_IMAGE_DEATHS = ("", "x-insufficient", "no-gold-world", "fact-unknown")
EXC_VOIDS = ("", "scope", "number", "factors", "prediction")  # why a qualifier lets in no real counterexample
Q_KINDS = ("locate", "whole", "per-cell")
Q_SERVES = ("x-value", "x-star-value", "target", "other-cause", "paired", "adjacent", "exemplar")
# What a picture is judged on: the target observation and every paired manifestation, the other things in
# the picture that depend on the law under test. Whether a form looks unlike reality, and so may be drawn,
# is still decided on the target alone (target_only).
JUDGED = ("target", "paired")
# A question asked in picture sides is answered with a side; the card writes its answers as the side
# where x is high or low, and the design of the image says which side that is.
SIDES = ("left", "right", "top", "bottom")
OPPOSITE = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}
SIDE_TOKENS = ("high-x side", "low-x side")
NULL_MAX_WORDS = 8           # a switch-off null phrase; it fills a form option
SENT_LABELS = ("reports-condition", "inferred-from-appearance", "other")
UNCLEAR = "unclear"
# An image goes on to reading, the design pre-check and the person only if it passes the screen
# (passes_screen): no hard reject, no criterion at 0, and at most MAX_UNSURE unsure marks (unsure_marks).
# Those that pass are ranked by their unsure marks, fewest first, then by the total.
CRITERIA = ("is_phenomenon", "feature_visible", "x_establishable")
MAX_UNSURE = 2
X_TYPES = ("continuous", "discrete", "binary")
X_SOURCES = ("visible", "upstream", "context")
CTX_SOURCES = ("photo-source", "generic", "stipulation")
SERVES = ("anomaly-real", "anomaly-counterfactual", "form-real", "form-counterfactual")  # the law options come later
HOW_SEEN = ("visible", "upstream", "source")   # a context route gives places (context_places), not values
THRESHOLD_SIDES = ("", "below", "above")   # a value's side of the card's threshold ("" when the screener is given none)
# A context route whose axis says x takes one value over the whole picture (a date, an hour, the sun's height)
# cannot give an image two values of x; it is not offered to the screener of a card that needs two or more.
WHOLE_PICTURE_AXIS = re.compile(r"one value (?:for|over) the whole|one value per (?:picture|photograph|image)|"
                                r"each photograph (?:carries|has) one|does not (?:vary|change) across the (?:picture|frame)",
                                re.IGNORECASE)
TERRAIN_NOT_ASKED = "not asked: the card needs one value of x, so the picture has no two ends to swap"
X_NOT_ASKED = "not asked: the card needs one value of x and has a context route, so the benchmark's question states it"
REVIEWER_GUIDE_MAX_WORDS = 130  # the four-part guide that explains the phenomenon to the person who selects the image




def has_word(text: str, words: list[str]) -> list[str]:
    hits = []
    for w in words:
        if w and re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", text, re.IGNORECASE):
            hits.append(w)
    return hits


def substring(needle: str, haystack: str) -> bool:
    return bool(needle) and canonical(needle) in canonical(haystack)


def norm(a) -> str:
    return canonical(str(a or "")).strip().lower()


def nonempty(payload: dict, dotted: str) -> str | None:
    cur = payload
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return f"missing field {dotted}"
        cur = cur[part]
    if cur in (None, "", [], {}):
        return f"empty field {dotted}"
    return None


_ANCHOR_DROP = {"its", "their", "his", "her", "it", "they"}


def stem(word: str) -> str:
    """Crude stem so that a plural matches its singular ('stresses' and 'stress', 'temperatures' and
    'temperature', 'bodies' and 'body'): strip one common suffix, then a final 'e' or 'y'."""
    w = word.lower()
    for suf in ("ies", "es", "s", "ing", "ed"):
        if suf == "s" and w.endswith("ss"):
            continue
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    return w[:-1] if w[-1:] in ("e", "y") and len(w) > 3 else w


def anchor_words(x: str) -> list[str]:
    """Content words of the paired x, stemmed."""
    stop = set(vocab_list(CHECK_VOCAB_FILE, "STOPWORDS")) | _ANCHOR_DROP
    return [stem(w) for w in re.findall(r"[\w'-]+", x.lower()) if w not in stop]


def anchor_kept(x: str, phrase: str) -> tuple[bool, list[str]]:
    """The card may reword x to fit the stems but must keep at least half of its content words,
    so the anchor cannot be swapped for another variable."""
    words = anchor_words(x)
    have = {stem(w) for w in re.findall(r"[\w'-]+", phrase.lower())}
    missing = [w for w in words if w not in have]
    need_n = (len(words) + 1) // 2
    return (len(words) - len(missing)) >= need_n, missing




def load_card(d: Path) -> dict:
    rec = need(d / F_CARD, "phenomenon card")
    if rec.get("verdict") != "designable":
        sys.exit(f"the phenomenon card is not designable ({rec.get('death')}); nothing to do")
    return rec




def load_candidates(d: Path) -> list[dict]:
    return [json.loads(l) for l in (d / "candidates.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def runs_dir(ws: Path) -> Path:
    return Workspace(ws).runs


def out_dir(ws: Path, phen: str) -> Path:
    """A phenomenon's folder is named by its pair.csv id: names repeat and change, ids do not."""
    d = runs_dir(ws) / pair_row(ws, phen)["phen_id"]
    d.mkdir(parents=True, exist_ok=True)
    return d


def step_dir(ws: Path, phen: str) -> tuple[dict, Path]:
    """The pair.csv row and the run folder of the phenomenon a step works on."""
    row = pair_row(ws, phen)
    d = runs_dir(ws) / row["phen_id"]
    d.mkdir(parents=True, exist_ok=True)
    return row, d


def pair_row(ws: Path, phen: str) -> dict:
    """The pair.csv row of a phen_id, or of a phenomenon name that names exactly one row."""
    import csv

    with (ws / "data-filtering" / "pair.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    hits = [r for r in rows if r["phen_id"] == phen] or [r for r in rows if r["phenomenon"].lower() == phen.lower()]
    if len(hits) > 1:
        sys.exit(f"{phen!r} names {len(hits)} rows of pair.csv ({', '.join(r['phen_id'] for r in hits)}); give the phen_id")
    if not hits:
        sys.exit(f"phenomenon {phen!r} not found in pair.csv")
    return hits[0]


def page_title(source_url: str) -> str:
    return urllib.parse.unquote(source_url.rsplit("/", 1)[-1]).replace("_", " ")


def page_text(ws: Path, source_url: str) -> str:
    title = page_title(source_url)
    key = hashlib.sha256(title.encode("utf-8")).hexdigest()
    cache = ws / "pages" / f"{key}.json"
    if cache.exists():
        return canonical(read_json(cache)["text"])
    client = WikiClient(ws / "pages")
    return canonical(client.full_extract(title))
