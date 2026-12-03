import json

import pytest

from cosmos import forms, grid, release, schema, stats
from cosmos.io import kept, next_attempt, read_json_or_none, retire, write_json
from cosmos.mdblocks import PromptFormatError, fill, parse_md


def test_write_json_is_whole_lf_and_indent_one(tmp_path):
    f = tmp_path / "a" / "x.json"
    write_json(f, {"k": ["v", "w"], "u": "café"})
    raw = f.read_bytes()
    assert b"\r" not in raw and raw.startswith(b'{\n "k"') and "café".encode("utf-8") in raw
    assert read_json_or_none(tmp_path / "missing.json") is None


def test_retire_and_kept(tmp_path):
    (tmp_path / "x.json").write_text("one", encoding="utf-8")
    into = retire(tmp_path, "x.json")
    assert into == tmp_path / "attempts" / "1" and not (tmp_path / "x.json").exists()
    (tmp_path / "x.json").write_text("two", encoding="utf-8")
    import hashlib
    sha = hashlib.sha256(b"one").hexdigest()
    assert kept(tmp_path, "x.json", sha) == into / "x.json"
    assert next_attempt(tmp_path).name == "2"


def test_fit_schema_drops_unknown_keys_and_reports_errors():
    sch = schema.obj({"a": schema.S, "b": schema.arr(schema.enum("x", "y"))})
    value, errors = schema.fit_schema({"a": "t", "b": ["x"], "extra": 1}, sch)
    assert errors == [] and value == {"a": "t", "b": ["x"]}
    _, errors = schema.fit_schema({"b": ["z"]}, sch)
    assert any("lacks the key a" in e for e in errors) and any("must be one of" in e for e in errors)
    assert schema.parse_json_object('```json\n{"k": 1}\n```') == {"k": 1}


def test_fill_rejects_unresolved_slot():
    assert fill("a [X] b", {"X": "1"}, "w") == "a 1 b"
    with pytest.raises(PromptFormatError):
        fill("a [X] [Y]", {"X": "1"}, "w")


def test_parse_md_frontmatter_and_sections():
    meta, sections = parse_md("---\nk: v\n---\n## S\nbody")
    assert meta == {"k": "v"} and sections == {"S": "body"}


def test_grid_cells():
    assert grid.grid_shape(800, 400) == (8, 4) and grid.grid_shape(400, 800) == (4, 8)
    assert grid.parse_cell("b3", 8, 4) == (1, 2) and grid.parse_cell("A9", 8, 4) is None
    assert grid.all_cells(2, 2) == ["A1", "B1", "A2", "B2"]


def test_forms_sentences():
    rec = {"x_kind": "ordered", "x": "the temperature", "y": "the rate", "values": [],
           "real": {"id": "m1", "subtype": "none", "form": "monotonic-increasing"},
           "forms": [{"id": "m2", "subtype": "reverse", "form": "monotonic-increasing", "z": "", "off": "", "picture": "It is flat."},
                     {"id": "m3", "subtype": "switch-off", "form": "constant", "z": "", "off": "zero", "picture": "Nothing."}]}
    assert forms.law_sentence(rec) == "The larger the temperature, the larger the rate."
    assert forms.form_sentence(rec, "m2") == "The larger the temperature, the larger the rate instead."
    assert forms.form_sentence(rec, "m3").endswith("switched-off level: zero.")
    text = forms.block(rec, ["m2", "m3"])
    assert text.startswith("■ The law\n") and "\n1. The larger" in text and "   In the picture: It is flat." in text
    binary = {**rec, "x_kind": "binary", "values": ["low", "high"]}
    assert forms.law_sentence(binary) == "The rate is larger with high than with low."
    assert forms.template("swap-variable", "monotonic-decreasing", "ordered").startswith("{y} no longer follows {x} but {z}: ")
    assert forms.REVERSAL["single-peak"] == "single-valley"


def test_release_totals_and_withdrawn(tmp_path):
    assert release.TOTALS["images"] == release.TOTALS["real_images"] + release.TOTALS["counterfactual_images"] == 1641
    release.check_totals(639, 639, 1002)
    with pytest.raises(SystemExit, match="phenomena"):
        release.check_totals(638, 639, 1002)
    d = tmp_path / "question-design" / "release"
    d.mkdir(parents=True)
    (d / "withdrawn.json").write_text(json.dumps([
        {"phen_id": "a", "package_sha256": "1", "from_release": "v9"},
        {"phen_id": "b", "package_sha256": "2", "from_release": "v11"}, {"phen_id": "c", "package_sha256": "3"}]), encoding="utf-8")
    assert release.withdrawn(tmp_path, "v10") == {("a", "1"), ("c", "3")}
    assert release.withdrawn(tmp_path) == {("a", "1"), ("b", "2"), ("c", "3")}
    with pytest.raises(SystemExit):
        release.release_number("11")
    rows = [{"phen_id": "a"}]
    path = tmp_path / "m.json"
    path.write_text(json.dumps({"phenomena": rows, "sha256": release.rows_sha256(rows)}), encoding="utf-8")
    assert release.load_manifest(path)["rows_ok"] is True


def test_real_candidate():
    pkg = {"letters": {"anomaly": {"consistent": "A"}},
           "gold": {"c1": {"live": True, "anomaly": "B"}, "c0": {"live": True, "anomaly": "A"}, "c2": {"live": False, "anomaly": "A"}}}
    assert release.real_candidate(pkg) == "c0"


def test_stats():
    assert stats.kappa(["a", "a", "b", "b"], ["a", "a", "b", "b"]) == 1.0
    assert stats.kappa(["a", "b", "a", "b"], ["a", "a", "b", "b"]) == 0.0
    assert stats.kappa([], []) is None
    assert stats.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert stats.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert stats.perm_p([1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6], draws=2000) < 0.01
    assert stats.phi([True, True, False, False], [True, True, False, False]) == 1.0
    out = stats.phenomenon_boot([1, 2, 3, 4], lambda fs: {"mean": sum(fs) / len(fs)}, reps=50)
    assert out["mean"]["value"] == 2.5 and len(out["mean"]["ci95"]) == 2
    d = stats.dprime(0, 10, 0, 10)           # clipped: finite
    assert d == pytest.approx(0.0)
    assert stats.dprime(9, 10, 1, 10) > 2
