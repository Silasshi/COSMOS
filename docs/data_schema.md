# Data schema

Records are JSON files written with indent 1, UTF-8 and LF line endings; a hash is a lower-case SHA-256 hex digest. A phenomenon is identified by `phen_id` (`phen-00001`, its row in `pair.csv`) and by `phenomenon_name_id` (its title as a slug, a hyphen and eight hexadecimal characters of the original image's id, for example `rainbow-f196c183`). A candidate is one version of a phenomenon's scene (`c1`, `c2`, ...); the real version is the one whose `is_real` is true.

## Workspace

```
<workspace>/
  data-filtering/
    01-collecting/  02-domain-filtering/  03-law-pairing/     ledgers and layer outputs of step a
    pair.csv                                                  one row per admitted phenomenon
  pages/  calls/  receipts/                                   cached Wikipedia pages, call records of step a, spot-check receipts
  scene-design/
    runs/<phen_id>/                                           step b: 01-phenomenon.json ... scene-card.json, events.jsonl
    selection-reopen.jsonl                                    selected images that failed their change lists
  image-construction/runs/<phen_id>/                          step c
  question-design/
    runs/<phen_id>/                                           step d: 07-phenomenon.json
    release/                                                  release lists, changes.jsonl, withdrawn.json
<evaluation>/
  checks/<list>.json   records/<setting>/<model>/<cell>/<unit>.json   validity/image-check/<phen_id>/
```

## Released dataset

The dataset is hosted on the Hugging Face Hub as [`Yuhongshi/COSMOS`](https://huggingface.co/datasets/Yuhongshi/COSMOS): one row per image, 639 phenomena, 1,641 images (639 real, 1,002 counterfactual) and 4,923 questions. Each row holds the image as the models receive it in the evaluation (a JPEG at quality 95), the phenomenon's name, discipline and law, the form the law takes in the image, the context, the full text of the three questions with their correct letters, and the attribution of the original image; the dataset card describes every column. `cosmos-eval hub-run` and `hub-score` read it (`docs/evaluation.md`). An image id is `<phenomenon_name_id>-<candidate_id>`, so a row joins the scene card and package of its phenomenon in a workspace.

## Pairing table

`data-filtering/pair.csv`: `phen_id, phenomenon, discipline, defining_feature, variable, variable_quote, source_url`. `discipline` is one of physics, chemistry, biology, earth science, astronomy; `variable_quote` is the sentence of the Wikipedia page, an exact substring of the page text, that says the characteristic feature depends on `variable`.

## Scene card

`scene-design/runs/<phen_id>/scene-card.json`: everything later steps need about one phenomenon on its selected original image.

| Field | Content |
|---|---|
| `phenomenon_name_id`, `pair` | The id and the row of `pair.csv`. |
| `original_image` | The image's source record (`source`, `source_url`, `license`, `license_short`, `author`, `title`, `credit`, `original_image_id`, `local_file`), its screening, and `reading`: the agreed `facts`, the labelled `sentences` and the `grid`. |
| `phenomenon` | The phenomenon card: `law` (`y`, `x`, the form `f`, `chain`, `target_observation`), `exceptions`, `questionnaire`, `menu` (the forms the modifications turn the law into, each with its expected appearance), `routes` (how x can be established), `values_needed`, and `derived` (which menu entries may be drawn). |
| `modification` | Whether the modification is of the relation or of the variable. |
| `candidates` | One per version: `id`, `menu_id`, `seat`, `subtype` (the modification: `none`, `reverse`, `flatten`, `switch-off`, `peak` or `swap-variable`), `form`, `is_real`, `role` (`gold` or `distractor`), `changes` (the change list), `demoted_at_change_lists`. |
| `context`, `reading`, `editing` | The context sentences, the values of x and the side where x is highest, and the regions the editor may change. |
| `traces`, `attributes`, `validation` | The real check and change-list traces; the attributes by which results are broken down (`law_form`, `x_type`, `x_source`, `chain_length`, `modification_subtype`, `gold_world_count`, `edit_region_count`); the check errors and the cost of the calls. |

## Phenomenon package

`question-design/runs/<phen_id>/07-phenomenon.json`: the unit the evaluation reads.

| Field | Content |
|---|---|
| `phen_id`, `phenomenon_name_id`, `state` | `state` is `assembled`, `checks-failed` or `dead`. |
| `review` | The image-review record the package was assembled from: `file`, `sha256`, `submitted`. |
| `identity` | The hashes of the scene card, the distractor and option files, and the version of each frozen prompt file. |
| `seed`, `order`, `letters` | The seed (hash of `phenomenon_name_id`); for each question, the substantive options in the phenomenon's order; and the letter of each option, the abstain option last. |
| `text` | `context` (the shared context block), `anomaly`, `law`, `form` (the full texts as sent), and `sha256` (the hash of each question's text). |
| `delivery` | How a question is posed: one user message, the image first, no system prompt, a fresh conversation. |
| `gold` | For each candidate, the correct letter of each question and `live` (an accepted image exists). |
| `items` | One per accepted image and question: `item_id` (`<phenomenon_name_id>-<candidate>-<question>`), `candidate_id`, `question` (`anomaly`, `law` or `form`), `image` (`file`, `sha256`, `served`: the model snapshot that drew it) and `gold`. |
| `receipt` | `checks` (every machine check, by name; an empty list is a pass) and `card_changes`. |

The options are, for `anomaly`: `consistent`, `inconsistent`; for `law`: `tested`, `no-law` and the two distractor laws; for `form`: one option per candidate. The abstain options are `cannot-determine` (Anomaly) and `nota` (Law and Form).

## Call record

Every model call of construction is stored by `cosmos.records.call_record`: `step`, `reader`, `original_image`, `attempt`, `prompt_file`, `prompt_template`, `prompt_version`, `prompt_sha256`, `channel`, `model`, `effort`, `run_by` (`pipeline_commit`), `model_actual`, `response_id`, `usage`, `tokens`, `cost_usd`, `billing`, `started`, `finished`, `seconds`, `images`, `user_text`, `output_text`. A failed try is stored too, with `error`, `error_kind` (`transport`) and an empty `output_text`. The evaluation record (`evaluation/run.py`) adds `setting`, `cell`, `unit_id`, `candidate_id`, `question`, `max_output_tokens`, `host`, `image` (the JPEG sent and its hash), `text_sha256`, `manifest_sha256`, `stop_reason` and `code_version`.

## Review records

| File | Content |
|---|---|
| `selection.json` | The selection of the original image: `phenomenon`, `reviewer`, `submitted`, `pick` (the rank chosen, `0` for none), `none_reason`, and the images `shown` with their rank. |
| `image-construction/runs/<phen_id>/03-review.json` | The image review: `variants` (per candidate: `verdict` `works` or `fails`, `state` `live` or `held`, the image, and the author's override if any), `scene` (`accepted` or `held`), `held`, `comment`, `submitted`, `snapshot`. |
| `03-causal-chain.json` | The causal-chain line of each version, with an `en` and an `rl` field. |
| `scene-design/runs/<phen_id>/events.jsonl` | The author's decisions, one JSON object per line: `time`, `who`, `event`, `candidate_id` where it applies, `what`, `why`. |
| `<evaluation>/validity/image-check/<phen_id>/<candidate>-<checker>.json` | The image check: `phen_id`, `phenomenon_name_id`, `cid`, `is_real`, `checker`, `reader`, `image`, `verdict` (`drawn`, `partly-drawn`, `not-drawn`, `extra-change`, `question`), `reason`, `check_errors`, `pipeline_commit`, `checked`. An author's acceptance over the check is `<candidate>-author.json`. |

## Release lists

`question-design/release/batch-<n>.json` (a later version in `v<v>/batch-<n>.json`):

```json
{"batch": 1, "generated": "...", "sha256": "<hash of the rows>",
 "phenomena": [{"phen_id": "phen-00001", "phenomenon_name_id": "...", "package_sha256": "<hash of 07-phenomenon.json>",
                "verdict": "ok", "decided": "..."}]}
```

`sha256` is the hash of the rows serialised with sorted keys, no spaces and UTF-8 as is (`cosmos.release.rows_sha256`). A list is never edited: a changed phenomenon appears in the next version with its new package hash and one line in `release/changes.jsonl` (`time`, `phen_id`, `phenomenon_name_id`, `manifest`, `what`, the image and text hashes before and after, `why`, `decided_by`). A phenomenon withdrawn after release is a row of `release/withdrawn.json` (`phen_id`, `package_sha256`, optionally `from_release`); it is left out of the evaluation and the list stays as it was.

`cosmos-eval check` writes `<evaluation>/checks/<list>.json`: the list's header, `code_version`, `checked`, one entry per phenomenon with its `problems`, and `passed` (the phenomena with no problem).

## Totals

The release has the totals of `cosmos.release.TOTALS`: 639 phenomena, 639 real images, 1,002 counterfactual images, 1,641 images in all and 4,923 questions. Scripts that count over the release stop when the counts differ.
