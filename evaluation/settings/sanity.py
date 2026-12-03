"""The two sanity settings, which take away one of the two inputs of a question.

  no-image     the context alone: the text of each question, once per phenomenon, with no image. What the model
               answers without seeing anything shows how far the context and the options alone give the answer away.
  no-context   the image alone: the text of each question with its context block left out, one call per image.

Both are cells of cells.py (settings "no-image" and "no-context", cells anomaly, law and form); this module names
them and builds their units.
"""

from __future__ import annotations

from pathlib import Path

from . import cells as C

SETTINGS = ("no-image", "no-context")


def units(ws: Path, pkgs: dict[str, dict], setting: str) -> list[dict]:
    """Every unit of a sanity setting: its three cells, Anomaly, Law and Form."""
    if setting not in SETTINGS:
        raise SystemExit(f"{setting} is not a sanity setting; one of {', '.join(SETTINGS)}")
    return [{**u, "cell": c.name} for c in C.cells_of(setting) for u in C.cell_units(ws, pkgs, setting, c.name)]
