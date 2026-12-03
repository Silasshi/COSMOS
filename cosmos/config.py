"""Credentials, locations and pipeline-wide constants.

* `secret(name)` reads a credential from the process environment and nowhere else.
* `workspace()` and `evaluation_root()` give the two folders the command-line tools read and write. They
  default to `./workspace` and `./runs`; a tool's `--workspace` and `--evaluation-dir` options replace
  them through `location_options` and `apply_location_options`.

Every function that touches the workspace takes it as an explicit argument; only the command-line
tools resolve it. This keeps tests hermetic: nothing in the library can silently fall through to a live
workspace.
"""

from __future__ import annotations

import functools
import os
import subprocess
from pathlib import Path

from .paths import calls_dir, layer_dir, pages_dir, receipts_dir  # noqa: F401  (re-exported)

DEFAULT_WORKSPACE = "./workspace"
DEFAULT_EVALUATION = "./runs"

_locations = {"workspace": Path(DEFAULT_WORKSPACE), "evaluation": Path(DEFAULT_EVALUATION)}

DISCIPLINES = ("physics", "chemistry", "biology", "earth science", "astronomy")

ENUM_MODEL = "claude-opus-5"
FILTER_MODEL = "claude-opus-5"
PAIR_MODEL = "claude-opus-5"

# Spot-check sampling is reproducible: the seed is part of the record.
SPOTCHECK_SEED = 20260831
SPOTCHECK_SAMPLE_SIZE = 20

PAIR_CSV_COLUMNS = (
    "phen_id",
    "phenomenon",
    "discipline",
    "defining_feature",
    "variable",
    "variable_quote",
    "source_url",
)


def secret(name: str) -> str:
    """A credential from the environment only; empty string when unset."""
    return os.environ.get(name, "")


def set_workspace(path: Path | str) -> None:
    _locations["workspace"] = Path(path)


def set_evaluation_root(path: Path | str) -> None:
    _locations["evaluation"] = Path(path)


def location_options(evaluation: bool = False):
    """A parent parser holding `--workspace` (and, with `evaluation`, `--evaluation-dir`); pass it to a
    command-line parser or sub-command as `parents=[location_options()]`."""
    import argparse

    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument("--workspace", default=DEFAULT_WORKSPACE, help="the dataset workspace folder (default: %(default)s)")
    if evaluation:
        parent.add_argument("--evaluation-dir", default=DEFAULT_EVALUATION,
                            help="the folder the evaluation writes to (default: %(default)s)")
    return parent


def apply_location_options(args) -> None:
    """Make the folders a parsed command line names the ones `workspace()` and `evaluation_root()` return."""
    if getattr(args, "workspace", None):
        set_workspace(args.workspace)
    if getattr(args, "evaluation_dir", None):
        set_evaluation_root(args.evaluation_dir)


def workspace() -> Path:
    """The dataset workspace folder."""
    ws = _locations["workspace"]
    if not ws.is_dir():
        raise SystemExit(f"{ws} is not a directory; name the dataset workspace with --workspace")
    return ws


def evaluation_root() -> Path:
    """The folder the evaluation writes to."""
    root = _locations["evaluation"]
    if not root.is_dir():
        raise SystemExit(f"{root} is not a directory; name the evaluation folder with --evaluation-dir")
    return root


@functools.lru_cache(maxsize=1)
def commit() -> str:
    """The version of this code a record was made with: `git describe` of the repository, else an
    empty string."""
    try:
        out = subprocess.run(
            ["git", "-C", str(Path(__file__).resolve().parent), "describe", "--always", "--dirty"],
            capture_output=True, text=True, timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""
