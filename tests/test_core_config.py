import argparse

import pytest

from cosmos import config


@pytest.fixture(autouse=True)
def restore_locations():
    saved = dict(config._locations)
    yield
    config._locations.update(saved)


def test_secret_reads_the_environment_only(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert config.secret("OPENROUTER_API_KEY") == ""
    monkeypatch.setenv("OPENROUTER_API_KEY", "from-env")
    assert config.secret("OPENROUTER_API_KEY") == "from-env"


def test_no_environment_variable_names_a_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("COSMOS_" + "WORKSPACE", str(tmp_path))
    config.set_workspace(tmp_path / "missing")
    with pytest.raises(SystemExit):
        config.workspace()


def test_the_defaults_are_workspace_and_runs_in_the_working_folder():
    assert config.DEFAULT_WORKSPACE == "./workspace" and config.DEFAULT_EVALUATION == "./runs"
    assert str(config._locations["workspace"]) == "workspace" and str(config._locations["evaluation"]) == "runs"


def test_the_command_line_options_set_the_folders(tmp_path):
    (tmp_path / "ws").mkdir()
    (tmp_path / "ev").mkdir()
    ap = argparse.ArgumentParser(parents=[config.location_options(evaluation=True)])
    config.apply_location_options(ap.parse_args(["--workspace", str(tmp_path / "ws"), "--evaluation-dir", str(tmp_path / "ev")]))
    assert config.workspace() == tmp_path / "ws" and config.evaluation_root() == tmp_path / "ev"


def test_a_parser_without_the_evaluation_option_leaves_it_alone(tmp_path):
    ap = argparse.ArgumentParser(parents=[config.location_options()])
    args = ap.parse_args([])
    assert not hasattr(args, "evaluation_dir") and args.workspace == "./workspace"


def test_provider_keys_come_from_secret(monkeypatch):
    from cosmos.errors import TransportError
    from cosmos.providers import openrouter

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(TransportError, match="OPENROUTER_API_KEY"):
        openrouter.call("s", "u", [], model="google/x")
