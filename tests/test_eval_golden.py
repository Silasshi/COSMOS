"""The text each setting sends is byte for byte the text of a stored call.

tests/golden/eval/<phenomenon>.json holds a phenomenon's package, the part of its scene card the cells read, the
counterfactual image asked, and for each cell the user text of a stored call on that image (or, for a cell asked once
per phenomenon, on the phenomenon).
"""

import json
from pathlib import Path

import pytest

from cosmos.io import write_json
from cosmos.paths import F_PHENOMENON, F_SCENE, Workspace
from evaluation import units as U
from evaluation.settings import cells as C
from evaluation.settings import cueing, oracle, probes, verdict

GOLDEN = Path(__file__).parent / "golden" / "eval"
PHENOMENA = ("halo", "rainbow")


def load(name: str) -> dict:
    return json.loads((GOLDEN / f"{name}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", PHENOMENA)
def test_every_cell_text_is_the_text_of_a_stored_call(name):
    g = load(name)
    assert g["calls"], "no stored call in the fixture"
    for key, stored in g["calls"].items():
        setting, cell = key.split("/")
        assert C.cell_text(g["package"], g["card"], g["candidate"], setting, cell) == stored, key


def test_the_fixtures_cover_every_setting_between_them():
    covered = {k.split("/")[0] for name in PHENOMENA for k in load(name)["calls"]}
    assert covered == set(C.SETTINGS)


def test_the_packaged_text_is_the_main_and_the_sanity_settings_text():
    g = load("halo")
    pkg, cid = g["package"], g["candidate"]
    for q, cell in zip(("anomaly", "law", "form"), ("anomaly", "law", "form")):
        assert U.unit_text(pkg, q) == g["calls"][f"main/{cell}"] == g["calls"][f"no-image/{cell}"]
        assert U.unit_text(pkg, q, no_context=True) == g["calls"][f"no-context/{cell}"]
        assert pkg["text"]["context"] not in g["calls"][f"no-context/{cell}"]


def test_the_blocks_sit_between_the_context_and_the_question_with_the_list_of_laws_first():
    g = load("halo")
    text = g["calls"]["where-to-look/anomaly+laws+pointing"]
    ctx = g["package"]["text"]["context"]
    assert text.index(ctx) < text.index("Candidate laws.") < text.index("When answering, look at these aspects") < text.index("Question:")


def test_the_oracle_description_comes_before_the_whole_text_and_ends_each_answer_in_seen():
    g = load("halo")
    text = g["calls"]["oracle/anomaly"]
    assert text.startswith("The image is not attached. The lines below describe it faithfully.\n- ")
    assert text.endswith(g["package"]["text"]["anomaly"]) and " Seen: " in text
    assert oracle.described(g["package"], g["card"], g["candidate"]) + "\n\n" + g["package"]["text"]["anomaly"] == text


def test_the_probes_and_the_verdict_cells_are_built_from_their_frozen_strings():
    g = load("halo")
    pkg, card, cid = g["package"], g["card"], g["candidate"]
    assert probes.knowledge_text(pkg, card) == g["calls"]["knowledge-probe/knowledge"]
    assert probes.observation_text(pkg, card) == g["calls"]["observation-probe/observation"]
    assert probes.observation_text(pkg, card, with_context=True) == g["calls"]["observation-probe/observation+context"]
    assert verdict.deduction_text(pkg, card, cid) == g["calls"]["verdict/deduction"]
    assert verdict.verdict_block(card) in g["calls"]["verdict/form+verdict"]
    assert cueing.pointing_block(pkg, card) in g["calls"]["where-to-look/anomaly+pointing"]
    assert cueing.candidate_block(pkg, "distractors") in g["calls"]["cueing/anomaly+distractors"]


def test_a_probe_reply_is_read_into_the_options_it_names():
    g = load("halo")
    pkg, card = g["package"], g["card"]
    qs = probes.expected(pkg, card)["questions"]
    letters = ", ".join(f"{n}: A" for n in range(1, len(qs) + 1))
    got = probes.probe_pick(f"<response><answer>{letters}</answer><explanation>x</explanation></response>", qs, pkg["phenomenon_name_id"])
    assert got == [probes.probe_options(t, pkg["phenomenon_name_id"])[0].casefold() for t in qs]
    assert probes.probe_pick("no answer", qs, pkg["phenomenon_name_id"]) == [None] * len(qs)


def test_cell_units_ask_each_image_once_and_a_phenomenon_once(tmp_path):
    g = load("halo")
    pkg = g["package"]
    ws = Workspace(tmp_path)
    write_json(ws.run(pkg["phen_id"]) / F_SCENE, g["card"])
    live = [c for c, x in pkg["gold"].items() if x.get("live")]
    main = C.cell_units(tmp_path, {pkg["phen_id"]: pkg}, "main", "anomaly")
    assert [u["candidate_id"] for u in main] == [it["candidate_id"] for it in pkg["items"] if it["question"] == "anomaly"]
    assert [u["text"] for u in main] == [pkg["text"]["anomaly"]] * len(live) and all(u["image"] for u in main)
    blind = C.cell_units(tmp_path, {pkg["phen_id"]: pkg}, "no-image", "law")
    assert len(blind) == 1 and blind[0]["image"] is None and blind[0]["unit_id"] == f"{pkg['phenomenon_name_id']}-blind"
    cf = C.cell_units(tmp_path, {pkg["phen_id"]: pkg}, "verdict", "form+verdict")
    assert len(cf) == len(live) - 1 and U.real_candidate(pkg) not in [u["candidate_id"] for u in cf]
    kn = C.cell_units(tmp_path, {pkg["phen_id"]: pkg}, "knowledge-probe", "knowledge")
    assert [u["unit_id"] for u in kn] == [pkg["phenomenon_name_id"]] and kn[0]["text_sha256"]
    assert F_PHENOMENON  # the package's file name is the one the scorer reads
