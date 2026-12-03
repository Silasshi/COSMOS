"""Where things live: the repository's prompt folder, the workspace layout and the file names of the
per-phenomenon records.

The names are those of the released records (`01-phenomenon.json`, `03-design.json`,
`04-change-lists.json`, `07-phenomenon.json`, ...).
"""

from __future__ import annotations

from pathlib import Path

PROMPTS_ROOT = Path(__file__).resolve().parent.parent / "prompts"
A_COLLECTION_PROMPTS = PROMPTS_ROOT / "construction" / "a_collection"

# File and folder names inside a phenomenon's run folder, by step.
F_CARD = "01-phenomenon.json"
F_EXP = "02a-expectations.json"
F_FETCH = "02b-fetch.json"
D_SCREEN = "02c-screening"
D_READ = "02d-reading"
F_PAIR = "pair.json"          # in D_READ: the reader pair of the phenomenon
D_PRE = "precheck"
F_PRE = "precheck.json"
F_DESIGN = "03-design.json"
F_CHANGE_LISTS = "04-change-lists.json"
F_SCENE = "scene-card.json"
F_PHENOMENON = "07-phenomenon.json"
F_EVENTS = "events.jsonl"

# Picks whose image failed the change lists are appended here (in the design folder of the workspace).
REOPEN = "selection-reopen.jsonl"


def layer_dir(ws: Path, layer: str) -> Path:
    return ws / "data-filtering" / layer


def pages_dir(ws: Path) -> Path:
    return ws / "pages"


def calls_dir(ws: Path) -> Path:
    return ws / "calls"


def receipts_dir(ws: Path) -> Path:
    return ws / "receipts"


class Workspace:
    """A dataset workspace folder and the places inside it."""

    def __init__(self, root: Path | str):
        self.root = Path(root)

    @property
    def pair_csv(self) -> Path:
        return self.root / "data-filtering" / "pair.csv"

    @property
    def pages(self) -> Path:
        return pages_dir(self.root)

    @property
    def calls(self) -> Path:
        return calls_dir(self.root)

    @property
    def receipts(self) -> Path:
        return receipts_dir(self.root)

    def layer(self, name: str) -> Path:
        return layer_dir(self.root, name)

    @property
    def design_dir(self) -> Path:
        return self.root / "scene-design"

    @property
    def runs(self) -> Path:
        """Per-phenomenon folders of the deduction steps."""
        return self.design_dir / "runs"

    @property
    def image_runs(self) -> Path:
        return self.root / "image-construction" / "runs"

    @property
    def question_runs(self) -> Path:
        return self.root / "question-design" / "runs"

    @property
    def release_dir(self) -> Path:
        return self.root / "question-design" / "release"

    def run(self, phen_id: str) -> Path:
        return self.runs / phen_id

    def events(self, phen_id: str) -> Path:
        return self.run(phen_id) / F_EVENTS
