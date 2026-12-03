"""The command lines: cosmos-review writes the author's events and the review record; cosmos-questions renders text."""
import json

import pytest

from construction.d_questions import cli as questions_cli
from construction.human_review import cli as review_cli
from cosmos.io import read_json, write_json
from cosmos.paths import F_PHENOMENON, Workspace

from test_review_image import PHEN, build


@pytest.fixture()
def ws(tmp_path, monkeypatch):
    return build(tmp_path)


def test_pull_hold_and_accept_from_the_command_line(ws, tmp_path):
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"ticked": ["Version 3"], "comment": "", "submitted": "t1"}), encoding="utf-8")
    assert review_cli.main(["--workspace", str(ws), "pull", "--phen", PHEN, "--answers", str(answers)]) == 0
    review = Workspace(ws).image_runs / PHEN / "03-review.json"
    assert read_json(review)["held"] == ["c3"]
    assert review_cli.main(["--workspace", str(ws), "hold", "--phen", PHEN, "--variant", "c2", "--by", "the author", "--why", "not drawn"]) == 0
    assert read_json(review)["held"] == ["c2", "c3"]
    assert review_cli.main(["--workspace", str(ws), "accept", "--phen", PHEN, "--variant", "c3", "--by", "the author", "--why", "drawn"]) == 0
    assert read_json(review)["held"] == ["c2"]


def test_a_decision_needs_who_and_why(ws):
    with pytest.raises(SystemExit):
        review_cli.main(["--workspace", str(ws), "hold", "--phen", PHEN, "--variant", "c2"])


def test_render_prints_the_text_of_an_assembled_phenomenon(ws, capsys):
    text = {"anomaly": "anomaly text", "law": "law text", "form": "form text"}
    write_json(Workspace(ws).question_runs / PHEN / F_PHENOMENON, {"state": "assembled", "text": text})
    assert questions_cli.main(["--workspace", str(ws), "render", "--phen", PHEN, "--question", "law"]) == 0
    assert capsys.readouterr().out.strip() == "law text"
    write_json(Workspace(ws).question_runs / PHEN / F_PHENOMENON, {"state": "dead"})
    with pytest.raises(SystemExit, match="nothing to render"):
        questions_cli.main(["--workspace", str(ws), "render", "--phen", PHEN])
