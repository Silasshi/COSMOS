# Evaluation

`cosmos-eval` poses the questions of COSMOS to a model, stores every reply, and scores the replies. Code is in `evaluation/`; no model writes any text that is sent.

## On the released dataset

`hub-run` and `hub-score` read the dataset as it is hosted on the Hugging Face Hub (`--dataset`, default `Yuhongshi/COSMOS`, or a local copy of the dataset's repository), which holds the full text of every question and its correct letter. They pose the questions as the main setting of the paper does and score the replies in the same way:

```
cosmos-eval hub-run   --model <key> [--evaluation-dir runs] [--limit n] [--workers n] [--retry]
cosmos-eval hub-score --model <key> [--evaluation-dir runs] [--out report.json]
```

`hub-run` checks each image's bytes against the row's `image_sha256` before sending it, and writes its records in the layout below (`records/main/<model>/<question>/<image id>.json`). `hub-score` prints, for each question, the accuracy on the real images, on the counterfactual images and on pairs, and the accuracy on pairs over all three questions.

## On a workspace

The settings of the paper beyond the main one need the packages and scene cards that the construction steps write (`docs/construction.md`); these commands read a workspace and a release list in it:

```
cosmos-eval check  --manifest <list>                              no model: the list and its packages against their hashes
cosmos-eval run    --manifest <list> --model <key> [--setting s]  one model over every unit of a setting
cosmos-eval score  --packages <folder> --records <folder> --model <key> [--setting s]
cosmos-eval render --manifest <list> --phen <phen_id> [--setting s] [--cell c]   the text a cell sends
```

`check`, `run` and `render` read `--workspace` (the packages, scene cards and images) and `--evaluation-dir` (where checks and records are written).

## Delivery

One call per unit, in a fresh conversation: a single user message with the image first and the text of the question after it, no system prompt, no tools. The image sent is a JPEG copy (quality 95) of the accepted image at its own size, named by its hash so that the name says nothing of the phenomenon. The reasoning effort is `high` where a model offers the setting. A reply may take up to 32,000 output tokens, reasoning included; a reply cut off at the cap is asked again with twice the cap (`--retry`). Sampling parameters are the provider's defaults.

The question ends with the reply format `<response><answer>X</answer><explanation>...</explanation></response>`.

## Check

`check` verifies, without a model, that the rows of the list hash to the value its header records; that each phenomenon's package hashes to the value of its row; that each of the three texts hashes to the value the package records and is built of the frozen strings in the frozen order (the instruction first, the context block, the stem, the options with the fixed options at their letters and the abstain option last, the response format at the end); that the gold is never the abstain option and agrees with the gold table; and that each accepted image hashes to its recorded value. The result is `<evaluation>/checks/<list>.json`; only the phenomena that pass are run.

## Settings

A setting is a group of cells run and scored together; `--setting` names it and `--cell` one of its cells. A cell asks one question, on every image, on the counterfactual images only, or once per phenomenon.

| Setting | Cells | What differs from the main setting |
|---|---|---|
| `main` | `anomaly`, `law`, `form` | Image and context. |
| `no-image` | `anomaly`, `law`, `form` | The context alone, once per phenomenon: how much the context and the options give away. |
| `no-context` | `anomaly`, `law`, `form` | The image alone: the context block is left out. |
| `oracle` | `anomaly`, `law`, `form`, `anomaly+laws`, `anomaly+expectation`, `anomaly+laws+expectation` | The image is replaced by an oracle description assembled from the scene card (the real image's reading, or its change list over that reading), placed before the instruction. The last three add the candidate laws or the expectation block. |
| `cueing` | `anomaly+laws`, `anomaly+distractors`, `anomaly+expectation`, `anomaly+laws+expectation`, `law+expectation`, `form+expectation` | Knowledge cueing: the candidate laws, the two distractor laws alone, or the expectation block (how the scene looks in the real world under the stated conditions) is set between the context and the question. |
| `where-to-look` | `anomaly+pointing`, `anomaly+laws+pointing` | The pointing block names the visual questions that judge the forms and gives no answer. |
| `verdict` | `form+verdict`, `deduction` | The model is told that the scene is inconsistent and that the law asked about differs (Form), or is told the image's form of the law and asked what the scene would look like (the deduction probe); counterfactual images only. |
| `knowledge-probe` | `knowledge` | No image; once per phenomenon: what the scene would look like in the real world under the context. |
| `observation-probe` | `observation`, `observation+context` | The image without the context, once per image: what the scene in the image looks like; with the whole instruction and context on the counterfactual images. |
| `multi-turn` | | One conversation per pair, seven turns in the order of the human study's pages: whether the model knows the phenomenon, then Anomaly, Law and Form on the first image, then on the second. A model that says it does not know the phenomenon stops there and the pair is not counted. `--pairs` is a JSON list of `{id, phen_id, candidate_id, first_image}`. |

Records are `<evaluation>/records/<setting>/<model>/<cell>/<unit id>.json`; a multi-turn record is `records/multi-turn/<model>/<pair id>/turn-<k>.json`. A record holds the text sent and its hash, the channel, model identifier and host, the reply (`output_text`), the stop reason, the usage and cost at list price, and the version of the code. A unit with a reply is not asked again; an earlier record that is replaced moves to `attempts/`.

## Models and channels

`evaluation/models.py` lists the 19 evaluated models, 9 proprietary and 10 open-source. `--model` takes the key of the list. Each model has its own channel and identifier; a model also served through OpenRouter can be called there with `--channel openrouter`. OpenRouter calls are pinned to one host with no fallback to another. Calls through the Anthropic Message Batches API at half price are available for the models on the Anthropic channel (`--batch`, with `--no-wait` to submit and return).

| Channel | Key in the environment |
|---|---|
| `anthropic` | `ANTHROPIC_API_KEY` |
| `openai` | `OPENAI_API_KEY` |
| `openrouter` | `OPENROUTER_API_KEY` |

The evaluation uses these API channels, which send exactly the request that is recorded.

## Reading a reply

The reader takes the single option letter inside the answer tag. Reasoning in `<think>` tags is set aside first. Tolerated around the letter: white space, lower case, a full stop or closing bracket after it, one wrapping of brackets or bold. Two answer tags with different letters, or none, give no letter.

A reply is one of:

| Class | Meaning |
|---|---|
| correct | The letter is the gold. |
| wrong | A substantive option that is not the gold. |
| abstain | The question's abstain option (cannot determine for Anomaly, "A law not listed here needs to differ" for Law, "None of the above" for Form). It is always last and never the gold. |
| refusal | Refused by the API, or a reply with no answer tag that says it will not answer. |
| unparsed | No single letter of the question's options in the answer tag. |
| failed | Truncated at the cap, or the call failed outside the model after every wait. Not scored; asked again. |
| missing | The unit is on no record. A cell with a missing unit is reported incomplete. |

Abstain, refusal and unparsed are scored as incorrect and reported apart.

## Scoring

A **pair** is a phenomenon's real image and one of its counterfactual images. A pair counts for a question when both images have a scored reply, and is right when both replies are correct. A pair counts over the three questions when all six replies are scored, and is right when all six are correct. The score report gives, per question and cell:

| Number | Counts |
|---|---|
| real | The correct replies on the real images (`Acc_real`). |
| counterfactual | The correct replies on the counterfactual images (`Acc_cf`). |
| paired | The pairs on which both replies are correct (`Acc_both`). |
| all | The pairs on which all six replies are correct (`Acc_all`), when the three questions are asked on every image. |

Each is a count over its denominator (`[k, n]`) with the mean's standard error clustered by phenomenon, since the units of one phenomenon are not independent, and a 95% interval; the report also gives a 95% interval from resampling whole phenomena (10,000 resamples, fixed seed). **Chance lines** are computed twice: in closed form (a uniformly random reply is right with probability one over the question's letters, and the two images of a pair are answered independently) and, with `--chance-reps`, by simulating a responder that picks uniformly among all options, abstain included, with the same scoring code. Chance is reported per question and never averaged across questions. A model that always gives the same answer on both images of a pair scores 0 on paired accuracy for that question, because the correct options differ.

`score` reads the records of a model in `<records>/<setting>/<model>/<cell>/` and the packages in `<packages>/<phen_id>/07-phenomenon.json`. Probe cells (`knowledge`, `observation`, `deduction`) are not option-letter questions and are not scored by `score`; `evaluation/settings/probes.py` reads their replies.

## Judges and statistics

`evaluation/judges/` holds the models used as judges. The explanation judges read a model's explanation against the answer key (the law and its forms, the derivation, what each image shows, the correct options): one judge reads the explanations of correct answers (Prompt 13), another codes the explanations of answers that keep the real-world form into seven categories (Prompt 14). `agreement.py` gives the agreement of two judges from different developers, as raw agreement and Cohen's kappa. A judge never judges the explanation of a model of its own developer. `real_image_audit.py` has two coders from different developers check the real images that most models call inconsistent.

`cosmos/stats.py` holds the statistics of the paper's analyses: Cohen's kappa, Spearman's correlation with a permutation test (100,000 permutations), the phi coefficient, resampling of phenomena, and the signal-detection summary (hit rate, false-alarm rate, d' and c) of how often a model departs from the real world.
