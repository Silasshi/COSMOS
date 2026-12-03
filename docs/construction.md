# Construction

COSMOS is built in four steps: (a) phenomenon collection, (b) law deduction, (c) image generation, (d) question design. Two human steps sit inside them: selecting the original image, and checking the generated images and the correct answers. Every step reads and writes a **workspace**, a folder named by `--workspace` (default `./workspace`); the layout is in `docs/data_schema.md`. The prompts of every step are in `prompts/` (`docs/prompts.md`).

Every model call is a fresh conversation that receives only the prompt of its step, without tools or web access. A call leaves a record under the `calls/` folder of its step: the text sent, the reply, the hashes of the prompt and the inputs, the channel, model and effort, the token usage and the cost. A reply that fails a machine check is asked again with the errors attached, up to three attempts; a third failure is recorded as `mechanical-unresolved`. A step that is run again moves its earlier output into `attempts/<n>/`; nothing is overwritten.

A call that fails outside the model (the network, the API refusing to serve it) waits and is tried again without using one of the three attempts.

## Channels

The steps call models through the API adapters of `cosmos/providers/`, which send exactly the request the step builds: Claude models through `anthropic` (`ANTHROPIC_API_KEY`), OpenAI models through `openai` (`OPENAI_API_KEY`), the others through `openrouter` (`OPENROUTER_API_KEY`). The step settings in the code name the channel, model and effort of each step: `SCREEN`, `DESIGN`, `CLAUDE_READER`, `GPT_READER` in `construction/b_deduction/common.py`, and the model constants of step a in `cosmos/config.py`. The image-editing endpoint of step c is the OpenAI API; image search uses Openverse credentials (`OPENVERSE_CLIENT_ID`, `OPENVERSE_CLIENT_SECRET`). Keys are read from the environment only.

## a. Phenomenon collection

Command: `cosmos` (`cosmos/cli.py`); code in `construction/a_collection/`. Models: Claude Opus 5 for the two passes (`ENUM_MODEL`, `FILTER_MODEL`, `PAIR_MODEL`). Every call is resumable through an append-only ledger.

| Command | What it does | Output (under `<workspace>/data-filtering/`) |
|---|---|---|
| `cosmos collect [--cells ids] [--workers n] [--finalize]` | A model proposes phenomena cell by cell over a fixed grid of the five disciplines (physics, chemistry, biology, Earth science, astronomy) and everyday settings, and names the English Wikipedia article of each. Code resolves every title against Wikipedia; only a real, non-disambiguation article enters the pool. A cell closes when a round adds too few new titles or after six rounds. | `01-collecting/` |
| `cosmos filter [--limit n] [--ids ...] [--finalize]` | Pass 1, observable: one page, one call. Is the subject a phenomenon of the natural world, can it itself be captured in a real image, and which of the five disciplines studies it. Code decides admission: an admitted row carries exactly one discipline, a discarded row one of five closed discard categories and a reason. | `02-domain-filtering/` |
| `cosmos pair [--limit n] [--ids ...] [--provisional] [--finalize]` | Pass 2, attributable: the model names the characteristic feature and the quantity x that the page says the feature depends on, with the sentence that says so. Code checks that the sentence is an exact substring of the page and that x occurs in it; a failed check is asked again once. | `03-law-pairing/` and `pair.csv` |
| `cosmos spotcheck <layer> [--port n]` | A local page for a human to read a sample of every discard class (and of the admitted pairs) with a fixed seed. | receipts in the layer's folder |
| `cosmos check` | Recomputes the cross-layer checks: the funnel balances, ids only disappear, every quote still verifies against the cached page text. Exit status 1 on a failure. | none |

`pair.csv` has one row per phenomenon: `phen_id, phenomenon, discipline, defining_feature, variable, variable_quote, source_url`.

## b. Law deduction

Command: `cosmos-deduce <step> --phen <phen_id or name>`; code in `construction/b_deduction/`. Every step writes into `<workspace>/scene-design/runs/<phen_id>/`. `cosmos-deduce render <step> --phen ...` prints the user text of a step's calls without calling a model.

| Step | Command | What it does | Output |
|---|---|---|---|
| Text-based derivation | `card` | One call reads the page and writes the phenomenon card: the law (the quantity y, the variable x, the form of y against x and the chain of laws that carries y to the visible feature), the exceptions the page allows, the questionnaire of visual questions about an image of the phenomenon, the menu of forms that the modifications turn the law into (with the expected appearance of every form), and the routes by which x can be established. Code derives which forms may be drawn and the death `no-gold-form`; the model never grades its own card. | `01-phenomenon.json` |
| Image retrieval | `expect`, `fetch [--limit n] [--more]`, `add-original-image` | A model writes the expectation sheet (what images look like, search queries). The fetch step builds a pool from the phenomenon's Wikipedia page, Wikimedia Commons, Openverse, iNaturalist and NASA, keeping only public-domain, CC0, CC BY and CC BY-SA images (`docs/licenses.md`). `add-original-image --original-image f.jpg --record f.licensing.json` adds a local image with its licensing record. | `02a-expectations.json`, `02b-fetch.json`, `candidates.jsonl` |
| Image screening | `screen [--jobs n] [--k n] [--original-images ids]` | One call per candidate: does it show the phenomenon, is its characteristic feature directly visible, which values of x can it establish. Code applies the hard rejects (text in the image, colours the source declares false) and ranks the pool. | `02c-screening/`, `ranking.json` |
| Image reading | `read --original-image <id16>` | Two models from different developers read the original image independently, in two rounds (the locate and whole-image questions, then per-cell questions on enlarged crops). An answer becomes a fact only if both give it; otherwise it is recorded as unclear. | `02d-reading/<id>/` |
| Design | `design --original-image <id16>` | One call writes the design of the image: the forms of the law it can tell apart, the values of x it shows, how x is established, the context sentences, and the regions the editor may change. Code checks it. | `precheck/<id>/03-design.json` |
| Selecting the original image | see below | A human picks one image among those whose reading and design pass. | `selection.json` |
| Change lists | `change-lists --original-image <id16>` | On the selected image, one call writes for every counterfactual form a change list that states how the facts would change. Code compares each change list with the form's expected appearance; a form on which they disagree is kept only as an option of Form, and a phenomenon left with no form on which they agree is removed. | `04-change-lists.json` |
| Selection and card | `select [--pick rank or id]`, `assemble-card` | The pick becomes the design; the scene card collects the phenomenon card, the original image's licence record and reading, the design, the candidates with their change lists and the context. | `03-design.json`, `scene-card.json` |

`construction/b_deduction/pipeline.py: run_phenomenon(phen)` chains the steps with the rules that decide how far each goes: the design pre-check runs on the ranked images until seven of them pass the checks, an image whose change lists fail is not shown again, and the pool is topped up (40, then 120 candidates) when too few pass. A phenomenon dies at the step that finds no usable image or no counterfactual form; its record names the death. `python -m construction.b_deduction.regression` runs the regression set kept in the workspace through the steps and checks the reference answers.

## c. Image generation

Command: `cosmos-generate <step> --phenomenon <phen_id> ...`; code in `construction/c_generation/`. Everything is written under `<workspace>/image-construction/runs/<phen_id>/`.

| Command | What it does | Output |
|---|---|---|
| `instruction` | One call writes the editing instruction of every counterfactual image from its change list: the Target part states the intended changes item by item, in absolute terms, without negation, describing objects by appearance, and a Preserve part lists what stays. The real image's instruction is a frozen reproduction request. The instruction never names the law. | `01-editing-instructions.json` |
| `base`, `estimate`, `edit` | The original image is scaled to a legal working size; `estimate` counts the images still to draw and their cost; `edit` draws one image of every version through the image-editing endpoint, with the dated snapshot named in every request. | `02-base.json`, `02-editing.json`, `02-editing/<candidate>/<k>.png` |
| `causal-chain` | One short line per version: the law as it holds in the version, what in the original image it acts on, and what the image then shows. Each line has an `en` field and an `rl` field; `rl` holds the text shown to the human raters. | `03-causal-chain.json` |
| `judge [--report]` | The VLM as judge sees the original image and the image under check, with the change list and the causal chain, and returns `drawn`, `partly-drawn`, `not-drawn`, `extra-change` or `question`. A verdict that the fault lies in the question is only marked for the human review. | `04-blind/<candidate>/judge.json` |
| `blind-read` | The two readers of the original image read every generated image without being told what it should show; code asks which candidate the facts so read fit (`ok`, `other`, `none`, `unverifiable`). The result goes to the judge as doubts, not as ground truth; it never removes an image by itself. | `04-blind/<candidate>/facts.json`, `solver.json` |
| `redraw [--max-usd n] [--report]`, `promote`, `recheck`, `pick`, `amend` | An image that the VLM as judge does not call drawn is redrawn from a rewritten editing instruction for up to three rounds of two images. `promote` puts a passed redraw in place; `pick` and `amend` record the author's decisions. | `05-redraw/<candidate>/` |
| `image-check run \| summary --out <folder> --check <check files>` | Every released image is checked once more by two checkers of different developers, each seeing the original image beside it. | `<evaluation>/validity/image-check/<phen_id>/<candidate>-<checker>.json` |
| `render instruction \| judge` | Prints the text a call would send. | none |

## d. Question design

Command: `cosmos-questions <step> --phen <phen_id>`; code in `construction/d_questions/`. Everything is written under `<workspace>/question-design/runs/<phen_id>/`.

| Command | What it does | Output |
|---|---|---|
| `distractors` | One call that sees the accepted images chooses the two distractor laws of Law (laws of the same physical system that a non-specialist may blame, but which alone would leave the characteristic feature as it is) and reviews the context, keeping only facts that someone in the scene would know without looking at the outcome and that no image overturns. | `05-distractors-and-context.json` |
| `options` | A second, text-only call words the options of the two distractor laws in the shape of the tested law, without any direction or form. Code fills the options of Form from the forms on the phenomenon card, one per form, including the forms that were never drawn. | `06-option-writing.json` |
| `assemble` | No model. Renders the three question texts from the frozen strings, draws the option order from a hash of the phenomenon id, puts the abstain option last, builds the gold table and one item per accepted image and question, and runs every machine check. | `07-phenomenon.json` |
| `run [--phen ...] [--workers n]` | The three steps for every accepted phenomenon. | |
| `drop-option`, `waive`, `revise-context` | The author's decisions, each appended to `events.jsonl`. | |
| `release <n>` / `release version <v> --by --why` | Writes release list `<n>`, or version `<v>` of the lists. A row is a phenomenon whose package is assembled from the review record as it stands and whose every image the image check calls drawn (or the author accepts over the check). `--add-batch` adds a list of the phenomena no list names yet. A version records every change in `changes.jsonl`. | `question-design/release/batch-<n>.json`, `v<v>/batch-<n>.json` |
| `render --phen ... [--question q]` | Prints the assembled question texts. | none |

The three questions are Anomaly (is the scene consistent with real-world laws), Law (which law must differ) and Form (which form the law takes in the image). Each ends with an abstain option that is never the correct answer. The questions of Anomaly and Law count a scene as consistent only if the real-world laws would be expected to produce it, not merely permit it. A phenomenon is established when its real image and at least one counterfactual image are accepted.

## Human steps

Commands: `cosmos-review <step> --phen <phen_id>`; code in `construction/human_review/`, with a README. Both steps are decided by a person who looks at a page or a picture; the answer is a small JSON file that a command reads.

1. **Selecting the original image.** `select-page` writes a static HTML page with at most seven images that passed reading and design, in rank order, a guide to the phenomenon, the criteria (the phenomenon complete and clear, the part to change large and unobstructed, a real-world image rather than a diagram) and the question "Which image shows the phenomenon best?" with "None of them". The reviewer saves `selection.json` (`{"pick": 2, "none_reason": "", "shown": [...]}`); `select --answers selection.json` records it.
2. **Checking the generated images.** `review-sheet` writes one sheet of the original image and every edited version, with the law, each version's causal-chain line and the context. The reviewer ticks the versions that do not work; `pull --answers answers.json` (`{"ticked": ["Version 2"], "comment": ""}`) writes `03-review.json`. A phenomenon is accepted when its real version and at least one counterfactual version are live. `hold` and `accept` record the author's decisions against the person's answer, or accept a whole phenomenon without a review; every later `pull` applies them again.
3. **Checking the correct answers.** `key-page` writes the data of a review page, one record per assembled phenomenon: the law, each version with its line, state, gold options and checks, and the three question texts. The page itself is yours to build on these records.

## Checking a release

`cosmos-eval check --manifest <list>` checks a release list against the packages and images it names, with no model (`docs/evaluation.md`). The totals of the release are in `cosmos/release.py`.
