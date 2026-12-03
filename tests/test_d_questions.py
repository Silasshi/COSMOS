"""Question design offline: the frozen strings read by section, the form statements rendered from their
templates, the phenomenon seed's option order, the checks of the distractor and context review and of the
distractor phrases, the call for law_buildable false asked once more, the assembly with its gold table, items and
checks, and the text of the questions byte for byte against golden files. The review records are built the way
`image_review.pull` writes them; the model is a fake Claude channel under the real `ask` loop, so no call leaves
the machine."""

import copy
import json
from pathlib import Path

import pytest
from PIL import Image

from construction.d_questions import assembly, common as c, distractors, options
from construction.human_review import key_review_page
from cosmos import providers
from cosmos.io import read_json, sha256_file, write_json
from cosmos.paths import F_SCENE, Workspace

GOLDEN = Path(__file__).parent / "golden" / "d"
NAMES = {"anomaly": "anomaly", "law": "law", "form": "form"}
PHEN = "phen-90001"
SNAPSHOT = "image-model-snapshot"


def golden(name: str) -> str:
    return (GOLDEN / name).read_bytes().decode("utf-8")


def make_card() -> dict:
    """A small prism phenomenon: a continuous x, four candidates (the real one, reversed, flattened, switched off)."""
    facts = [
        {"id": "q1", "q": "q1", "kind": "locate", "serves": "target", "question": "Which cells hold the coloured band on the card?",
         "answer": ["C2", "D2"]},
        {"id": "q2", "q": "q2", "kind": "whole", "serves": "target", "question": "Which colour is at the top end of the band?", "answer": "red"},
        {"id": "q3", "q": "q3", "kind": "whole", "serves": "target", "question": "Which colour is at the bottom end of the band?",
         "answer": "violet"},
        {"id": "q4", "q": "q4", "kind": "whole", "serves": "other-cause", "question": "Is the room around the prism dark?", "answer": "yes"},
        {"id": "q5", "q": "q5", "kind": "whole", "serves": "target", "question": "How many colours can be told apart?", "answer": "unclear"},
    ]
    menu = [
        {"id": "m1", "subtype": "none", "form": "monotonic-decreasing", "x_star": "", "null": "", "is_real": True, "hits": []},
        {"id": "m2", "subtype": "reverse", "form": "monotonic-increasing", "x_star": "", "null": "", "is_real": False,
         "hits": [{"case": "mechanism", "what": "A mirrored spectrum seen upside down", "cause": "a mirror", "excluded_by": "no mirror"}]},
        {"id": "m3", "subtype": "flatten", "form": "constant", "x_star": "", "null": "", "is_real": False,
         "hits": [{"case": "mechanism", "what": "An overexposed white band", "cause": "too much light", "excluded_by": "a dim beam"}]},
        {"id": "m4", "subtype": "switch-off", "form": "constant", "x_star": "", "null": "1, the same as the air around it",
         "is_real": False, "hits": []},
    ]

    def cand(i, m, changes):
        return {"id": f"c{i}", "menu_id": m["id"], "seat": i, "subtype": m["subtype"], "form": m["form"], "x_star": m["x_star"],
                "is_real": m["is_real"], "role": "gold", "reason": "", "constant": "", "pivot": "", "refs": [], "x_star_values": [],
                "blocked_by": [], "demoted_at_change_lists": "", "status": "candidate", "changes": changes}

    return {
        "phenomenon_name_id": "prism-spectrum-0a1b2c3d",
        "pair": {"phen_id": PHEN, "phenomenon": "Prism spectrum", "discipline": "physics", "defining_feature": "a band of colours",
                 "variable": "wavelength", "variable_quote": "", "source_url": "https://en.wikipedia.org/wiki/Prism"},
        "original_image": {"description": "A glass prism splits a beam of sunlight into a band of colours on a card.",
                  "reading": {"facts": facts, "grid": {"cols": 4, "rows": 3, "text": "4 columns, 3 rows"},
                              "sentences": [{"n": 1, "text": "A glass prism splits a beam of sunlight into a band of colours on a card.",
                                             "label": "reports-condition"}]}},
        "phenomenon": {"law": {"y": {"statement": "The refractive index of the glass.", "phrase": "the refractive index of the glass"},
                               "x": {"statement": "The wavelength of the light.", "phrase": "the wavelength of the light", "type": "continuous",
                                     "values": []},
                               "f": {"statement": "The index falls as the wavelength grows.", "form": "monotonic-decreasing",
                                     "support": {"grounded": True, "quote": ""}},
                               "law_name": "Dispersion (of glass)",
                               "chain": [{"law": "Dispersion", "quantity": "index", "step": "sets each colour's index"},
                                         {"law": "Snell's law of refraction", "quantity": "bending", "step": "bends each colour"}],
                               "target_observation": "the order of the colours along the band"},
                       "menu": menu},
        "modification": {"class": "relation"},
        "candidates": [
            cand(1, menu[0], []),
            cand(2, menu[1], [{"fact": "q2", "to": "violet", "appearance": "A violet stripe runs along the top end of the band.", "like": ""},
                              {"fact": "q3", "to": "red", "appearance": "A red stripe lies at the bottom end.", "like": ""}]),
            cand(3, menu[2], [{"fact": "q2", "to": "white", "appearance": "The whole band is one white stripe.", "like": ""}]),
            cand(4, menu[3], [{"fact": "q2", "to": "there is no band", "appearance": "A plain bright spot sits where the beam lands.",
                               "like": ""}]),
        ],
        "context": [
            {"id": "k1", "text": "A beam of sunlight enters the prism from the left of the picture.", "source": "stipulation",
             "sentences": [], "refs": ["q1"], "serves": ["anomaly-counterfactual", "form-counterfactual"]},
            {"id": "k2", "text": "The room around the prism is dark.", "source": "stipulation", "sentences": [], "refs": ["q4"],
             "serves": ["anomaly-real"]},
        ],
        "card_version": "card-v1",
    }


def build(ws: Path, card: dict | None = None, held=("c3",)) -> Path:
    """A workspace with the scene card, the drawn images, their editing record and a review record as pull() writes it."""
    card = card or make_card()
    sd = Workspace(ws).runs / PHEN
    sd.mkdir(parents=True)
    write_json(sd / F_SCENE, card)
    d = c.image_runs_dir(ws) / PHEN
    edited, reviewed_ = [], []
    for i, cand in enumerate(card["candidates"]):
        f = d / "02-editing" / cand["id"] / "1.png"
        f.parent.mkdir(parents=True)
        Image.new("RGB", (32, 16), (40 * i, 80, 120)).save(f)
        img = {"k": 1, "file": f"02-editing/{cand['id']}/1.png", "sha256": sha256_file(f), "generation_id": f"g-{cand['id']}",
               "served": SNAPSHOT}
        edited.append({"candidate_id": cand["id"], "is_real": cand["is_real"], "images": [{**img, "cost_usd": 0.04, "checks": []}]})
        works = cand["id"] not in held
        reviewed_.append({"candidate_id": cand["id"], "is_real": cand["is_real"], "verdict": "works" if works else "fails",
                          "state": "live" if works else "held", "reason": "" if works else "the band is still coloured",
                          "image": {k: img[k] for k in ("file", "sha256", "k", "generation_id", "served")}})
    write_json(d / "01-editing-instructions.json", {"phen_id": PHEN, "card_sha256": sha256_file(sd / F_SCENE)})
    write_json(d / "02-editing.json", {"phen_id": PHEN, "snapshot": SNAPSHOT, "variants": edited, "state": "done"})
    real_live = any(v["is_real"] and v["state"] == "live" for v in reviewed_)
    cf_live = any(not v["is_real"] and v["state"] == "live" for v in reviewed_)
    write_json(d / "03-review.json", {"phen_id": PHEN, "form_id": "F", "language": "", "reviewer": "",
                                         "submitted": "2026-01-01T10:00:00Z", "submissions": 1, "snapshot": SNAPSHOT,
                                         "variants": reviewed_, "scene": "accepted" if real_live and cf_live else "held",
                                         "held": [v["candidate_id"] for v in reviewed_ if v["state"] == "held"], "read": "t"})
    return ws


DISTRACTORS = {
    "law_buildable": True,
    "distractors": [
        {"id": "d1", "description": "How much light the glass faces reflect depends on the angle at which the beam meets them.",
         "law_name": "Fresnel reflection", "why_near": "A shiny prism could seem to throw the colours around.", "target_changes": False,
         "reason": "Reflection changes the glare on the faces, not where each colour lands."},
        {"id": "d2", "description": "How much light the glass absorbs depends on the thickness of glass crossed.",
         "law_name": "Beer-Lambert law", "why_near": "A tinted prism could seem to colour the band.", "target_changes": False,
         "reason": "Absorption dims the band evenly and leaves the order of its colours."},
    ],
    "considered": [{"description": "Snell's law at the faces", "reason": "on the chain"}],
    "context": [
        {"id": "k1", "action": "keep", "text": "", "reason": "",
         "protects": [{"image": "c2", "explanation": "without it the band could be a spectrum seen from the other side"}]},
        {"id": "k2", "action": "revise", "text": "The room around the prism is dark, and the beam is its only light.",
         "reason": "Says what is lit.", "protects": [{"image": "real", "explanation": "other lamps could add a second band"}]},
    ],
    "add": [{"text": "The card behind the prism is plain white.", "source": "stipulation", "sentences": [], "refs": ["q4"],
             "protects": [{"image": "c4", "explanation": "a dark card could hide a band"}], "reason": "Without it the empty card is unclear."}],
}
OPTIONS = {"distractors": [{"id": "d1", "y_phrase": "the reflectance of the glass", "x_phrase": "the angle of the light"},
                           {"id": "d2", "y_phrase": "the absorbance of the glass", "x_phrase": "the path length of the light"}]}


@pytest.fixture()
def claude(monkeypatch):
    """The Claude channel replaced: each call takes the next reply and keeps what it was sent."""
    state = {"replies": [], "sent": []}

    def call(system, user, images, model="", effort="", json_schema=None, **_):
        state["sent"].append({"system": system, "user": user, "images": [p.name for p in images],
                              "formats": [Image.open(p).format for p in images], "effort": effort, "model": model})
        return {"text": json.dumps(state["replies"].pop(0)), "model_actual": model, "response_id": f"r{len(state['sent'])}",
                "usage": {}, "tokens": {}, "cost_usd": 0.0}
    monkeypatch.setitem(providers.CHANNELS, "anthropic", call)
    return state


def run_all(ws, claude):
    claude["replies"] += [DISTRACTORS, OPTIONS]
    distractors.cmd_distractors(ws, PHEN)
    options.cmd_options(ws, PHEN)
    return assembly.cmd_assemble(ws, PHEN)


# ---------------------------------------------------------------- the frozen strings and the statements


def test_the_frozen_strings_are_read_by_section():
    fz = c.frozen()
    assert len(fz["ordered"]) == 10 and set(fz["binary"]) == {"monotonic-increasing", "monotonic-decreasing", "constant-level",
                                                               "constant-null"}
    assert fz["nota"] == "None of the above." and fz["law_option"] == "How [Y] depends on [X]."
    assert fz["law_nota"] == "A law not listed here needs to differ."              # attribution's catch-all names an unlisted law
    assert fz["instruction"].startswith("Assume that the image faithfully shows a scene.")
    assert fz["definition"].startswith("Under the conditions the context specifies, the scene is consistent")
    assert {"real", "counterfactual", "normal", "modified"} <= set(fz["marker"]) and "camera" in fz["context_banned"]
    assert set(c.versions()) == {p.name for p in c.FROZEN_FILES} | {"distractors-and-context.md", "option-wording.md"}


def test_the_identification_statements_follow_the_templates():
    question, statements, errs = c.form_render(make_card(), c.frozen())
    assert errs == []
    assert question == ("Question: Taking the image and the context above as true, in the world shown in the image, how does the "
                        "refractive index of the glass depend on the wavelength of the light? In the options below, \"it\" means the "
                        "refractive index of the glass and \"the variable\" means the wavelength of the light.")
    assert statements == {"c1": "It keeps decreasing as the variable increases, across the values in the scene.",
                          "c2": "It keeps increasing as the variable increases, across the values in the scene.",
                          "c3": "It stays at one level for every value of the variable, still switched on.",
                          "c4": "It is switched off for every value of the variable: 1."}      # the null value cut at its comma


def test_a_binary_x_lists_its_two_values_and_reads_a_step_as_its_direction():
    card = make_card()
    card["phenomenon"]["law"]["x"].update(type="binary", values=["no salt", "salt"])
    card["candidates"][1]["form"] = "step-up"
    card["phenomenon"]["menu"][3]["null"] = "none; the drops stay clear"
    question, statements, errs = c.form_render(card, c.frozen())
    assert errs == [] and question.endswith("?\nCase (1): no salt.\nCase (2): salt.") and '"it" means' not in question
    assert statements["c2"] == "It is greater in case (2) than it is in case (1)."
    assert statements["c4"] == "It is switched off in case (1) and case (2): none."
    card["candidates"][1]["form"] = "single-peak"
    assert c.form_render(card, c.frozen())[2] == ["c2: the form single-peak has no statement for a binary x"]


def test_the_variable_class_offers_the_variables_themselves():
    card = make_card()
    card["modification"]["class"] = "variable"
    card["candidates"] = card["candidates"][:2]
    card["phenomenon"]["menu"][1].update(subtype="swap-variable", x_star="the temperature of the glass")
    question, statements, errs = c.form_render(card, c.frozen())
    assert question.endswith("which variable does the refractive index of the glass depend on?") and errs == []   # no terms sentence
    assert statements == {"c1": "The wavelength of the light.", "c2": "The temperature of the glass."}


def test_the_identification_check():
    card, fz = make_card(), c.frozen()
    _, statements, errs = c.form_render(card, fz)
    assert options.form_check(card, statements, errs) == []
    card["phenomenon"]["menu"][3]["null"] = "a plain bright spot where the beam lands on the card, nothing else"
    _, statements, errs = c.form_render(card, fz)
    out = options.form_check(card, statements, errs)
    assert any("factor of 1.5" in e for e in out) and not any("null value" in e for e in out)   # the words are not checked
    card["candidates"][1]["form"] = "monotonic-decreasing"
    _, statements, errs = c.form_render(card, fz)
    assert any("same statement" in e for e in options.form_check(card, statements, errs))


def test_the_option_order_comes_from_the_phenomenon_seed_only():
    keys = ["tested", "d1", "d2", "no-law"]
    assert c.order("name-1", "law", keys) == c.order("name-1", "law", list(reversed(keys)))
    firsts = {c.order(f"name-{i}", "anomaly", ["consistent", "inconsistent"])[0] for i in range(40)}
    assert firsts == {"consistent", "inconsistent"}                                       # neither option has a fixed letter
    phenomenon = c.phenomenon(make_card(), make_card()["context"], OPTIONS["distractors"], c.frozen())
    assert all(phenomenon["letters"][q][c.ABSTAIN[q]] == "ABCDEFG"[len(phenomenon["order"][q])] for q in c.QUESTIONS)


# ---------------------------------------------------------------- 04-05: distractors and the context


def check_distractors(p):
    return distractors.distractor_check(make_card(), ["c2", "c4"], c.frozen())[0](p)


def test_the_distractor_check_passes_a_clean_reply():
    assert check_distractors(copy.deepcopy(DISTRACTORS)) == []


def edit(path, value):
    def apply(p):
        node = p
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = value
        return p
    return apply


@pytest.mark.parametrize("change,needle", [
    (edit(["distractors", 1, "id"], "d3"), "exactly d1 and d2"),
    (edit(["distractors", 0, "target_changes"], True), "target_changes must be false"),
    (edit(["distractors", 0, "why_near"], " "), "why_near is empty"),
    (edit(["distractors", 1, "description"], DISTRACTORS["distractors"][0]["description"]), "same description"),
    (edit(["distractors", 0, "law_name"], "Snell's law of refraction"), "a law on the chain"),
    (edit(["distractors", 1, "description"], "The dispersion of the air around the prism."), "names the law under test"),
    (edit(["distractors", 1, "description"], "A mirrored spectrum seen upside down, by a mirror."), "excluded mechanism"),
    (edit(["context", 1, "text"], "The room is dark, and Fresnel reflection works as usual."), "appears in the context"),
    (edit(["context"], list(reversed(DISTRACTORS["context"]))), "in the order given"),
    (edit(["context", 1, "reason"], ""), "a revise needs its new text and a reason"),
    (edit(["context", 0], {"id": "k1", "action": "remove", "text": "", "reason": "", "protects": []}), "a remove needs a reason"),
    (edit(["context", 0, "protects"], []), "protects is empty"),
    (edit(["context", 0, "protects", 0, "image"], "c3"), "neither real nor an accepted edited image"),
    (edit(["context", 0, "protects", 0, "explanation"], ""), "has no explanation"),
    (edit(["add", 0, "source"], "photo-source"), "names the numbers of source sentences"),
    (edit(["context", 1, "text"], "The camera sees a dark room."), "camera"),
    (edit(["context", 1, "text"], "The index increases toward violet."), "increases"),
    (edit(["add", 0, "text"], "The card shows dispersion of white light."), "Dispersion"),
    (edit(["add", 0, "text"], "The card is 30 cm behind the prism."), "numbers ['30']"),
])
def test_the_distractor_check_fires_on_what_it_owns(change, needle):
    errs = check_distractors(change(copy.deepcopy(DISTRACTORS)))
    assert any(needle in e for e in errs), errs


def test_law_buildable_false_is_asked_once_more_and_then_taken(tmp_path, claude):
    build(tmp_path)
    no = {**copy.deepcopy(DISTRACTORS), "law_buildable": False, "distractors": []}
    claude["replies"] += [no, no]
    rec = distractors.cmd_distractors(tmp_path, PHEN)
    assert rec["state"] == "law-unbuildable" and rec["law_buildable_asked_again"] and len(claude["sent"]) == 2
    assert "asked once more, with the reasons you gave: Snell's law at the faces: on the chain" in claude["sent"][1]["user"]
    with pytest.raises(SystemExit, match="ended law-unbuildable"):
        options.cmd_options(tmp_path, PHEN)
    claude["replies"] += [no, DISTRACTORS]
    assert distractors.cmd_distractors(tmp_path, PHEN, redo=True)["state"] == "done"


def test_the_distractor_step_sees_the_accepted_images_and_records_every_context_change(tmp_path, claude):
    build(tmp_path)
    claude["replies"].append(DISTRACTORS)
    rec = distractors.cmd_distractors(tmp_path, PHEN)
    sent = claude["sent"][0]
    assert sent["images"] == ["c1.jpg", "c2.jpg", "c4.jpg"] and set(sent["formats"]) == {"JPEG"}   # c3 was held: not shown
    assert sent["model"] == "claude-opus-5-5" and sent["effort"] == "high"
    assert "id: c2\n" in sent["user"] and "id: c4\n" in sent["user"] and "id: c3\n" not in sent["user"]
    assert "m2 (reverse, monotonic-increasing): A mirrored spectrum seen upside down" in sent["user"]
    assert "k1 | stipulation | anomaly-counterfactual, form-counterfactual | A beam of sunlight" in sent["user"]
    assert "It is switched off for every value of the variable: 1." in sent["user"] and "Dispersion (of glass)\nDispersion" in sent["user"]
    assert rec["state"] == "done" and rec["card_revision"] == 1
    assert [k["text"] for k in rec["context"]] == ["A beam of sunlight enters the prism from the left of the picture.",
                                                    "The room around the prism is dark, and the beam is its only light.",
                                                    "The card behind the prism is plain white."]
    d = c.run_dir(tmp_path, PHEN)
    (entry,) = c.change_log(d)
    assert [(c["id"], c["action"]) for c in entry["changes"]] == [("k2", "revise"), ("a1", "add")]
    assert entry["changes"][0]["before"] == "The room around the prism is dark." and entry["images_touched"] is False
    assert len(list((d / "calls").glob("distractors-context-*.json"))) == 1
    claude["replies"].append(DISTRACTORS)
    assert distractors.cmd_distractors(tmp_path, PHEN, redo=True)["card_revision"] == 2
    assert (d / "attempts" / "1" / c.F_DISTRACTORS).exists() and len(c.change_log(d)) == 2


def test_three_check_failures_in_a_row_are_mechanical_unresolved(tmp_path, claude):
    build(tmp_path)
    bad = edit(["distractors", 0, "target_changes"], True)(copy.deepcopy(DISTRACTORS))
    claude["replies"] += [bad, bad, bad]
    rec = distractors.cmd_distractors(tmp_path, PHEN)
    assert rec["state"] == "mechanical-unresolved" and rec["context"] == [] and len(claude["sent"]) == 3
    assert "failed these machine gates" in claude["sent"][1]["user"] and not c.change_log(c.run_dir(tmp_path, PHEN))


def test_a_phenomenon_without_an_accepted_real_image_gets_no_call(tmp_path, claude):
    build(tmp_path, held=("c1",))
    with pytest.raises(SystemExit, match="not established"):
        distractors.cmd_distractors(tmp_path, PHEN)
    assert claude["sent"] == []


# ---------------------------------------------------------------- 04-06: option writing


def check_options(p, scene=None):
    card, fz = make_card(), c.frozen()
    scene = scene if scene is not None else c.scene_words(card, card["context"], fz["stop"])
    return options.options_check(card, ["d1", "d2"], fz, scene)(p)


def test_the_option_check_passes_phrases_of_one_register():
    assert check_options(copy.deepcopy(OPTIONS)) == []


@pytest.mark.parametrize("change,needle", [
    (edit(["distractors", 1, "id"], "d9"), "exactly ['d1', 'd2']"),
    (edit(["distractors", 0, "y_phrase"], "The refractive index of the glass"), "quantity of the law under test"),
    (edit(["distractors", 0, "y_phrase"], "the normal reflectance of the glass"), "marker words"),
    (edit(["distractors", 1], dict(OPTIONS["distractors"][0], id="d2")), "same phrases"),
    (edit(["distractors", 0], {"id": "d1", "y_phrase": "glare", "x_phrase": "angle"}), "factor of 1.5"),
])
def test_the_option_check_fires_on_what_it_owns(change, needle):
    errs = check_options(change(copy.deepcopy(OPTIONS)))
    assert any(needle in e for e in errs), errs


def test_the_scene_word_check_counts_all_three_options_alike():
    scene = {"light", "glass", "refractiv", "index", "wavelength"}
    p = {"distractors": [{"id": "d1", "y_phrase": "the reflectance of a surface", "x_phrase": "the angle of incidence"},
                         {"id": "d2", "y_phrase": "the absorbance of a medium", "x_phrase": "the thickness crossed"}]}
    errs = check_options(p, scene)
    assert len(errs) == 1 and "['glass', 'index', 'light', 'refractive', 'wavelength']" in errs[0]
    assert check_options(copy.deepcopy(OPTIONS), {"light", "glass"}) == []                     # the distractors name them too


def test_the_option_step_renders_the_statements_and_asks_for_the_phrases_without_images(tmp_path, claude):
    build(tmp_path)
    claude["replies"] += [DISTRACTORS, OPTIONS]
    distractors.cmd_distractors(tmp_path, PHEN)
    rec = options.cmd_options(tmp_path, PHEN)
    sent = claude["sent"][1]
    assert sent["images"] == [] and "d1 | How much light the glass faces reflect" in sent["user"]
    assert "quantity phrase: the refractive index of the glass" in sent["user"] and "\ncounterfactual\n" in sent["user"]
    assert rec["state"] == "done" and rec["form"]["errors"] == [] and rec["form"]["statements"]["c4"].endswith(": 1.")
    assert rec["law"]["d2"] == "How the absorbance of the glass depends on the path length of the light."


# ---------------------------------------------------------------- 04-07: assembly


def test_the_phenomenon_package(tmp_path, claude):
    build(tmp_path)
    pkg = run_all(tmp_path, claude)
    assert pkg["state"] == "assembled" and not any(pkg["receipt"]["checks"].values())
    fid = pkg["phenomenon_name_id"]
    for q in c.QUESTIONS:                                                     # one text per question, byte for byte
        assert pkg["text"][q] == golden(f"{fid}.{NAMES[q]}.txt")
    assert [i["item_id"] for i in pkg["items"]] == [f"{fid}-{cid}-{q}" for cid in ("c1", "c2", "c4") for q in c.QUESTIONS]
    L = pkg["letters"]
    assert pkg["gold"]["c1"] == {"anomaly": L["anomaly"]["consistent"], "law": L["law"]["no-law"], "form": L["form"]["c1"], "live": True}
    assert pkg["gold"]["c2"] == {"anomaly": L["anomaly"]["inconsistent"], "law": L["law"]["tested"], "form": L["form"]["c2"], "live": True}
    assert pkg["gold"]["c3"]["live"] is False and pkg["gold"]["c3"]["form"] == L["form"]["c3"]   # a dead candidate keeps its option
    assert all(i["gold"] != L[i["question"]][c.ABSTAIN[i["question"]]] for i in pkg["items"])
    assert pkg["items"][0]["image"]["file"] == f"image-construction/runs/{PHEN}/02-editing/c1/1.png"
    ident = pkg["identity"]
    assert ident["card_revision"] == 1 and ident["files"]["prompt06-anomaly.md"]["version"] == "5.0"
    assert ident["files"]["distractors-and-context.md"]["version"].startswith("v")
    assert [e["revision"] for e in pkg["receipt"]["card_changes"]] == [1] and "image first" in pkg["delivery"]


def test_a_phenomenon_whose_review_kept_no_counterfactual_image_is_dead(tmp_path):
    build(tmp_path, held=("c2", "c3", "c4"))
    pkg = assembly.cmd_assemble(tmp_path, PHEN)
    assert (pkg["state"], pkg["cause"]) == ("dead", "the review accepted no counterfactual image") and "items" not in pkg


def test_the_assembly_refuses_inputs_that_no_longer_belong_together(tmp_path, claude):
    build(tmp_path)
    run_all(tmp_path, claude)
    d = c.run_dir(tmp_path, PHEN)
    claude["replies"].append(DISTRACTORS)
    distractors.cmd_distractors(tmp_path, PHEN, redo=True)                               # new distractors, options not written again
    pkg = assembly.cmd_assemble(tmp_path, PHEN, redo=True)
    assert pkg["state"] == "checks-failed" and pkg["items"] == []
    assert any("other distractors" in e for e in pkg["receipt"]["checks"]["inputs"])
    assert list(d.glob(f"attempts/*/{c.F_PHENOMENON}"))
    Image.new("RGB", (32, 16), (0, 0, 0)).save(c.image_runs_dir(tmp_path) / PHEN / "02-editing" / "c2" / "1.png")
    rv = c.review(tmp_path, PHEN, make_card())
    assert any("not the image drawn and reviewed" in p for p in rv["problems"])


def test_the_assembly_checks_the_context_against_the_change_record(tmp_path, claude):
    build(tmp_path)
    run_all(tmp_path, claude)
    f = c.run_dir(tmp_path, PHEN) / c.F_CHANGES
    entry = json.loads(f.read_text(encoding="utf-8"))
    f.write_text(json.dumps({**entry, "context_sha256": "0" * 64}) + "\n", encoding="utf-8")
    pkg = assembly.cmd_assemble(tmp_path, PHEN, redo=True)
    assert pkg["state"] == "checks-failed" and pkg["receipt"]["checks"]["card-changes"]


def test_a_card_changed_after_the_images_were_drawn_is_refused(tmp_path, claude):
    build(tmp_path)
    claude["replies"].append(DISTRACTORS)
    card = make_card()
    card["context"][0]["text"] = "A beam of sunlight enters the prism."
    write_json(c.card_file(tmp_path, PHEN), card)
    with pytest.raises(SystemExit, match="another version of the scene card"):
        distractors.cmd_distractors(tmp_path, PHEN)


def test_run_takes_every_accepted_phenomenon_through_the_steps_once(tmp_path, claude):
    build(tmp_path)
    claude["replies"] += [DISTRACTORS, OPTIONS]
    assert assembly.accepted(tmp_path) == [PHEN]
    assert assembly.cmd_run(tmp_path, [], workers=1) == {PHEN: "assembled: assembled"}
    assert len(claude["sent"]) == 2
    assert assembly.cmd_run(tmp_path, [], workers=1) == {PHEN: "assembled: assembled"}        # nothing asked again
    assert len(claude["sent"]) == 2
    held = tmp_path / "held"
    build(held, held=("c2", "c3", "c4"))                                              # no counterfactual image accepted
    assert assembly.accepted(held) == []



def test_the_review_page_reads_the_lettered_options_of_a_question():
    text = "Context:\n- A prism.\n\nQuestion: Which?\n\nOptions:\nA. Yes, it is consistent.\nB. No, it is inconsistent.\nC. Cannot determine.\n\nRespond in exactly this format."
    assert key_review_page.options(text) == {"A": "Yes, it is consistent.", "B": "No, it is inconsistent.", "C": "Cannot determine."}


def test_the_author_drops_an_option_without_an_image_and_waives_the_length_check(tmp_path, claude):
    build(tmp_path)                                                  # c3 is held: no accepted image
    with pytest.raises(SystemExit, match="accepted image"):
        assembly.cmd_drop_option(tmp_path, PHEN, "c2", "the author", "no")
    assembly.cmd_drop_option(tmp_path, PHEN, "c3", "the author", "its statement is also true of the flattened image")
    phenomenon = run_all(tmp_path, claude)
    assert phenomenon["state"] == "assembled" and "c3" not in phenomenon["order"]["form"] and "c3" not in phenomenon["gold"]
    rec = read_json(c.run_dir(tmp_path, PHEN) / c.F_OPTIONS)
    assert rec["author"] == {"dropped": ["c3"], "waived": []} and "c3" not in rec["form"]["statements"]
    long = tmp_path / "long"
    card = make_card()
    card["phenomenon"]["menu"][3]["null"] = "a plain bright spot where the beam lands on the card, nothing else at all"
    build(long, card)
    claude["replies"] += [DISTRACTORS, OPTIONS]
    distractors.cmd_distractors(long, PHEN)
    assert options.cmd_options(long, PHEN)["state"] == "form-unbuildable"
    assembly.cmd_waive(long, PHEN, "form-length", "the author", "the two lengths do not point to the answer here")
    claude["replies"] += [OPTIONS]
    assert options.cmd_options(long, PHEN, redo=True)["state"] == "done"


def test_the_author_revises_the_context_and_the_distractors_and_options_stay(tmp_path, claude):
    build(tmp_path)
    run_all(tmp_path, claude)
    d = c.run_dir(tmp_path, PHEN)
    options = read_json(d / c.F_OPTIONS)
    keeps = [{"image": "real", "explanation": "other lamps could add a second band"}]

    def change(text, protects=keeps):
        return [{"id": "k2", "action": "revise", "text": text, "reason": "the audit found the lamp", "protects": protects}]
    for bad, needle in ((change("The room has been dark for 3 hours."), "numbers"),
                        (change("The room around the prism is dim.", []), "protects is empty"),
                        (change("The room is dark, so Fresnel reflection is weak."), "appears in the context"),
                        ([{"id": "k9", "action": "revise", "text": "x", "reason": "r", "protects": keeps}], "not a sentence")):
        with pytest.raises(SystemExit, match=needle):
            assembly.cmd_revise_context(tmp_path, PHEN, bad, "the author", "audit")
    assert len(c.change_log(d)) == 1                                           # a refused revision writes nothing
    entry = assembly.cmd_revise_context(tmp_path, PHEN, change("The room around the prism is dim.") + [
        {"id": "a1", "action": "remove", "reason": "the card is seen to be white"}], "the author (run by a session)", "the audit")
    assert entry["revision"] == 2 and entry["images_touched"] is False and entry["who"].startswith("the author")
    assert [(c["id"], c["action"], c["before"]) for c in entry["changes"]] == [
        ("k2", "revise", "The room around the prism is dark, and the beam is its only light."),
        ("a1", "remove", "The card behind the prism is plain white.")]
    rec = read_json(d / c.F_DISTRACTORS)
    assert [(k["id"], k["text"]) for k in rec["context"]] == [("k1", "A beam of sunlight enters the prism from the left of the picture."),
                                                              ("k2", "The room around the prism is dim.")]
    assert rec["card_revision"] == 2 and rec["payload"] == DISTRACTORS and len(claude["sent"]) == 2      # no model was asked
    kept = read_json(d / c.F_OPTIONS)
    assert kept["payload"] == options["payload"] and kept["law"] == options["law"] and kept["kept_at_revision"] == 2
    pkg = assembly.cmd_assemble(tmp_path, PHEN, redo=True)
    assert pkg["state"] == "assembled" and "- The room around the prism is dim." in pkg["text"]["anomaly"] and "plain white" not in pkg["text"]["form"]
    assert [e["revision"] for e in pkg["receipt"]["card_changes"]] == [1, 2] and pkg["identity"]["card_revision"] == 2
    events = [json.loads(x) for x in (Workspace(tmp_path).runs / PHEN / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert events[-1]["event"] == c.REVISED and events[-1]["revision"] == 2


def test_run_with_redo_does_every_step_again(tmp_path, monkeypatch):
    seen = []
    for name in ("cmd_distractors", "cmd_options", "cmd_assemble"):
        monkeypatch.setattr(assembly, name, lambda ws, phen, redo=False, _n=name: seen.append((_n, phen, redo)) or {"state": "done"})
    assembly.cmd_run(tmp_path, ["phen-1"], workers=1, redo=True)
    assert seen == [("cmd_distractors", "phen-1", True), ("cmd_options", "phen-1", True), ("cmd_assemble", "phen-1", True)]
