# Human review

Two steps of construction are decided by a person. Neither needs a form service: the person looks at a page or a
picture, and the answer is a small JSON file that a command reads. Everything is in English.

All commands take the workspace from `--workspace` and a phenomenon by `--phen <phen_id>`.

## Selecting the original image

The page shows the original images that passed the design pre-check (at most seven, in rank order), the guide to the
phenomenon (what it is, the law, every version the design can draw, what does not count), the criteria for picking,
and the question "Which image shows the phenomenon best?" with the option "None of them" and an optional reason.

```
cosmos-review select-page --phen phen-00001            # writes <design run folder>/selection.html
```

The reviewer opens the file in a browser, picks, and presses "Save the pick", which saves `selection.json`:

```json
{"pick": 2, "none_reason": "", "shown": [{"n": 1, "rank": 1, "original_image_id": "..."}, {"n": 2, "rank": 2, "original_image_id": "..."}]}
```

`pick` is the rank of the chosen image, `0` for none of them. Record it (the pick is checked against the images the
page shows, and the file is written into the phenomenon's design run folder, where `cosmos-deduce select` reads it):

```
cosmos-review select --phen phen-00001 --answers selection.json [--reviewer <label>]
```

## Reviewing the edited images

```
cosmos-review review-sheet --phen phen-00001     # writes the sheet and prints the question
```

The reviewer sees one sheet with the original image and every edited version, each labelled in its corner
(`Original`, `Version 1`, ...), together with the law in one sentence, each version's causal-chain line and the
context sentences (`construction.c_generation.causal_chain`). The question is "Which versions do not work?": a
version does not work when its line does not make sense, the picture does not show what the line says, or it
differs plainly from the original image or does not look like a real image. Ticking none means all work.

The answers are a JSON file:

```json
{"ticked": ["Version 2"], "comment": "the second change is not drawn"}
```

(`ticked` lists the versions that do not work, as labels or numbers; `comment` is optional; `submitted` may name the
time of the answer.) Read it into the review record `03-review.json`:

```
cosmos-review pull --phen phen-00001 --answers answers.json [--reviewer <label>]
```

A version that works is live, a ticked one is held. The scene is accepted when the real version and at least one
counterfactual version are live.

### The author's decisions

The author may overrule a person. Each decision is an event in the phenomenon's `events.jsonl`, and the review record
is settled again; every later `pull` applies the decisions again.

```
cosmos-review hold   --phen phen-00001 --variant c2 --by <who> --why <why>   # a version stays held
cosmos-review accept --phen phen-00001 --variant c3 --by <who> --why <why>   # a version is live
cosmos-review accept --phen phen-00001 --by <who> --why <why>                # the whole phenomenon, without a review
```

## The author's page

```
cosmos-review key-page
```

writes `<workspace>/question-design/review-page/phenomena.json`, one record per assembled phenomenon (the law, each
version with its line, state, gold options and check marks, the three question texts), the sheets as JPEG files and
the same sheets in packs of data URIs. The records are the data of a page of the author's own making.

## Modules

| Module | What it holds |
|---|---|
| `explanation.py` | the explanation of a phenomenon's law and versions (one model call, cached) |
| `selection_page.py` | the selection page and `record_pick` |
| `image_review.py` | the versions shown, the sheet, `pull`, `settle`, the author's decisions |
| `key_review_page.py` | the data of the author's page |
| `cli.py` | `cosmos-review` |
