<p align="center">
  <img src="assets/cosmos_logo.png" width="110" alt="COSMOS logo">
</p>

<h1 align="center">COSMOS</h1>

<p align="center">
  <b>Can AI Do Visually Grounded Scientific Reasoning in Counterfactual Worlds?</b>
</p>

<p align="center">
  <a href="https://www.linkedin.com/in/yuhong-shi-silas/">Yuhong Shi</a><sup>1</sup>,
  <a href="https://seannwu.github.io">Sean Wu</a><sup>2</sup>,
  <a href="https://samyu0304.github.io">Junchi Yu</a><sup>1</sup>,
  <a href="https://www.linkedin.com/in/suliu-sl/">Su Liu</a><sup>3</sup>,
  <a href="https://samchen2003.github.io">Yupeng Chen</a><sup>1</sup>,
  <a href="https://scholar.google.com/citations?user=WR875gYAAAAJ">Linjie Li</a><sup>4</sup>,
  <a href="https://eng.ox.ac.uk/people/philip-torr">Philip Torr</a><sup>1</sup>,
  <a href="https://qhlin.me">Kevin Qinghong Lin</a><sup>1</sup>
  <br>
  <sup>1</sup>University of Oxford&emsp;<sup>2</sup>Stanford University&emsp;<sup>3</sup>University of Cambridge&emsp;<sup>4</sup>University of Washington
</p>

<p align="center">
  <a href="https://cosmos-sci.github.io"><img src="https://img.shields.io/badge/Project-Page-2E5AA8?style=flat&logo=googlechrome&logoColor=white" alt="Project page"></a>
  <a href="https://huggingface.co/datasets/Yuhongshi/COSMOS"><img src="https://img.shields.io/badge/Dataset-Hugging%20Face-FFD21E?style=flat&logo=huggingface&logoColor=black" alt="Dataset on Hugging Face"></a>
  <a href="https://cosmos-sci.github.io/#compare"><img src="https://img.shields.io/badge/Leaderboard-19%20VLMs-D7263D?style=flat" alt="Leaderboard"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/Code-Apache%202.0-555555?style=flat" alt="Code license: Apache 2.0"></a>
  <a href="docs/licenses.md"><img src="https://img.shields.io/badge/Data-CC%20BY--SA%204.0-555555?style=flat" alt="Data license: CC BY-SA 4.0"></a>
</p>

<p align="center">
  <img src="assets/teaser.png" width="100%" alt="Deduction, induction and abduction on one rainbow, and the counterfactual rainbow of Visual Deduction">
</p>

**COSMOS disentangles scientific reasoning from memorization.** An illustration of three representative forms of scientific reasoning (deduction, induction, and abduction) on one rainbow, whose colors are ordered by wavelength. We test VLMs by asking them to explain what an image shows. On the real image, memorization and reasoning from the image give the same answer. To avoid this, our "Visual Deduction" constructs the counterfactual image by reversing the color order, as if the refractive index of water increased with wavelength, so that memorization fails and only reasoning from the image succeeds. GT denotes the ground-truth law that each image depicts.

## News

- **2026-12-03**: The code is released.
- **2026-12-02**: The dataset is released on [Hugging Face](https://huggingface.co/datasets/Yuhongshi/COSMOS).

## Abstract

Most scientific discoveries begin with abduction—identifying an anomaly and then formulating a hypothesis to explain it. Humans observe such anomalies most naturally through vision, as when the positron was discovered in a cloud-chamber photograph. However, testing whether vision-language models (VLMs) can reason in this way poses two obstacles: familiar phenomena can be explained from memorized knowledge, and arbitrary visual anomalies are not scientifically explainable. Motivated by this, we introduce the Counterfactual Scientific Multimodal Space (COSMOS), a testbed for visually grounded scientific reasoning with 4,923 questions on 1,641 real and counterfactual images across five natural sciences. COSMOS is built by "Visual Deduction": first modifying a scientific law (e.g., letting the refractive index of water increase with wavelength), then inferring how the modified law would manifest in real-world images (a rainbow whose colors appear in reverse order), making the resulting anomalies explainable yet impossible to resolve through memorization alone. To fully diagnose VLMs' capabilities, we ask three separate questions about every image: "Anomaly" (whether the scene obeys real-world laws), "Law" (which law has changed), and "Form" (what form it has taken). Across nineteen VLMs, we find that (i) scientific reasoning in counterfactual worlds is substantially harder than in the real world, (ii) VLMs' scientific reasoning is biased toward real-world priors: most of their wrong answers on counterfactual images give the real-world answer, and (iii) VLMs struggle to recognize and accept anomalies in images. The main bottleneck lies in grounding scientific reasoning in visual perception.

## Visual Deduction

<p align="center">
  <img src="assets/visual_deduction.png" width="85%" alt="The real image, an arbitrary anomaly and two counterfactual images of a rainbow">
</p>

**One phenomenon under Visual Deduction.** The real image and two counterfactual images of a rainbow, beside an arbitrary anomaly (Wrong) that follows from no law. Only the counterfactual images are both memorization-resistant and explainable by a modified law.

## Construction

<p align="center">
  <img src="assets/construction.png" width="100%" alt="The four steps of the COSMOS construction">
</p>

**Illustration of the COSMOS construction.** **(a) Phenomenon collection**: phenomena from Wikipedia are kept only if they are observable, attributable, discernible, and illustrable. **(b) Law deduction**: a model modifies the law of each phenomenon and deduces step by step how the scene should appear, once from text alone and once from a retrieved image, and the result is written as an **editing instruction** only when the two agree. **(c) Image generation**: from the original image that a human picks, the **AIGC model** renders the real and the counterfactual images. The *VLM as judge* has an image redrawn when the image does not show the change as designed or also alters other parts of the image, and the *human in the loop* admits the phenomenon or sends its design back to (b). **(d) Question design**: every image of a phenomenon receives the same context and three questions, which differ only in their correct answers.

## Examples

<p align="center">
  <img src="assets/examples.png" width="100%" alt="Real and counterfactual images from chemistry, biology, Earth science and astronomy with one model's answers">
</p>

**Examples from four natural sciences.** One phenomenon each from chemistry, biology, earth science, and astronomy, with its real and counterfactual images and GPT-6 Luna's answers to the three questions. The questions are simplified slightly for clarity and brevity.

## Results

<p align="center">
  <img src="assets/human_study.png" width="100%" alt="Accuracy of the human participants and four VLMs on the questionnaires of the human study">
</p>

**Humans against the VLMs (%).** Acc<sub>both</sub> on each question and Acc<sub>all</sub> (All) of the participants, Claude Fable 5.2 and the ablation models on the 215 questionnaires the participants completed. Each model's bars show it answering a whole questionnaire in one conversation (multi-turn), and the tick on each bar shows it answering each question in a separate call (single-turn).

The [leaderboard](https://cosmos-sci.github.io/#compare) on the project page gives the main results of all nineteen VLMs.

## Dataset

The dataset is hosted on the Hugging Face Hub as [`Yuhongshi/COSMOS`](https://huggingface.co/datasets/Yuhongshi/COSMOS). Each of its 1,641 rows is one image of one of 639 phenomena, with the full text of its three questions as the models receive them and their correct letters.

```python
from datasets import load_dataset

cosmos = load_dataset("Yuhongshi/COSMOS", split="test")
row = cosmos[0]
row["image"]                 # a PIL image
print(row["form_question"])  # the instruction, the context, the question, the lettered options and the answer format
print(row["form_answer"])
```

The dataset card describes every column. Ten phenomena, two per discipline, are also in `data/sample/` with their images and need no download (`data/README.md`).

## Evaluate a model

Python 3.10 or later:

```
git clone https://github.com/Silasshi/COSMOS.git && cd COSMOS
pip install -e .
export ANTHROPIC_API_KEY=...           # the key of the model's channel (.env.example lists them)
cosmos-eval hub-run   --model claude-opus-5-5
cosmos-eval hub-score --model claude-opus-5-5
```

`hub-run` poses every question of every image as the paper does: one fresh call per image and question, a single user message with the image first and the question's text after it, no system prompt, high reasoning effort where the model offers it, and up to 32,000 output tokens. Every reply is stored under `runs/records/`, so a run that stops can be started again and asks only what has no reply yet, and `--retry` asks again the calls that failed or were cut off. `hub-score` reads each reply into an option letter and prints, for each question, the accuracy on the real images, on the counterfactual images and on pairs. A pair is a phenomenon's real image and one of its counterfactual images, and it counts as correct only when both images are answered correctly. The last line is the accuracy on pairs over all three questions. The leaderboard on the project page reports these measures for the nineteen models of the paper.

`--model` takes a key of `evaluation/models.py`, which lists the nineteen models of the paper with the channel, identifier and reasoning setting each was called with. To evaluate another model, add an entry there. `--dataset` reads a local copy of the dataset in place of the Hub. The paper's other settings (no image, no context, the oracle description, knowledge cueing, the probes and the multi-turn setting) need the packages and scene cards that the construction writes, and run on a workspace with `cosmos-eval run` (`docs/evaluation.md`).

## Build the benchmark

The four steps of the construction pipeline and its human review, as the paper's appendix describes them. Each step reads and writes the workspace (`--workspace`, default `./workspace`), one folder per phenomenon, and stores every model call. `docs/construction.md` gives the files and options of each command.

| Step | Commands | Result |
|---|---|---|
| a. Phenomenon collection | `cosmos collect`, `cosmos filter`, `cosmos pair`, `cosmos spotcheck`, `cosmos check` | `pair.csv`: phenomena with a Wikipedia page, a characteristic feature and the quantity x it depends on |
| b. Law deduction | `cosmos-deduce card`, `expect`, `fetch`, `screen`, `read`, `design`, `change-lists`, `select`, `assemble-card` | the scene card: the law, the original image, its reading, the forms that can be drawn and their change lists |
| c. Image generation | `cosmos-generate instruction`, `base`, `edit`, `causal-chain`, `judge`, `blind-read`, `redraw`, `promote`, `image-check` | the real and counterfactual images, each checked by the VLM as judge |
| d. Question design | `cosmos-questions distractors`, `options`, `assemble`, `release` | the package of the phenomenon and the release lists |
| Human review | `cosmos-review select-page`, `select`, `review-sheet`, `pull`, `hold`, `accept`, `key-page` | the selected original image, the review of the generated images, and the data of the review of the correct answers |

Two decisions are made by a person: which retrieved image becomes the original image of a phenomenon, and which generated images do not work. Neither needs a form service. `cosmos-review select-page` and `review-sheet` write a page or a picture, and the person's answer is a small JSON file that `cosmos-review select --answers` and `pull --answers` read:

```
{"pick": 2, "none_reason": ""}                         selection of the original image (the rank shown; 0 for none)
{"ticked": ["Version 2"], "comment": ""}                the versions that do not work (an empty list: all work)
```

`cosmos-deduce render`, `cosmos-generate render` and `cosmos-questions render` print the text of a model call without making it, and `construction/human_review/README.md` describes the human steps. Every prompt a model receives is in `prompts/`, one file per prompt, and `prompts/README.md` maps the prompts printed in the paper to their files.

## Installation and tests

```
pip install -e ".[dev]"   # the package, its six commands, their dependencies and pytest
python -m pytest -q       # offline: no network and no model calls
```

Credentials are read from the process environment only: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and `OPENROUTER_API_KEY` for the three model channels, and `OPENVERSE_CLIENT_ID` and `OPENVERSE_CLIENT_SECRET` for image retrieval in step b. `.env.example` lists every variable with an empty value. Claude models are called through `anthropic`, OpenAI models through `openai` and the others through `openrouter`, and each call sends exactly the request that is recorded. Image editing uses the OpenAI image endpoint.

## Repository layout

<details>
<summary>The folders of the repository</summary>

```
cosmos/            shared library: settings and paths, JSON and CSV helpers, hashing, prompt loader, reply schemas,
                   the call loop with waits, call records, scoring, statistics, the release lists
  providers/       one API adapter per channel: anthropic, openai, openrouter
construction/
  a_collection/    step a: enumeration, domain filtering, law pairing, spot-check page, cross-layer checks
  b_deduction/     step b: text-based derivation, retrieval, screening, image reading, design, change lists, scene card
  c_generation/    step c: editing instruction, image editing, causal chain, VLM as judge, blind reading, redraw, image check
  d_questions/     step d: distractor laws and context, option wording, assembly, release lists
  human_review/    the human steps: selection page, image review, review-page data
evaluation/        the models, the runner and scoring on the Hub dataset and on a workspace; settings/ and judges/
prompts/           every prompt a model receives, one file per prompt, with the frozen strings
data/              the sample and the description of the dataset
docs/              construction, evaluation, data schema, licenses
tests/             offline tests, with small fixtures in tests/golden/
assets/            the logo and the figures of this page
```

</details>

## License

The code, including the prompts, is released under the Apache License 2.0 (`LICENSE`). The dataset is released under CC BY-SA 4.0, and `docs/licenses.md` explains why and how to attribute its images.

## Citation

```bibtex
@misc{shi2026cosmos,
  title  = {Can AI Do Visually Grounded Scientific Reasoning in Counterfactual Worlds?},
  author = {Shi, Yuhong and Wu, Sean and Yu, Junchi and Liu, Su and Chen, Yupeng and Li, Linjie and Torr, Philip and Lin, Kevin Qinghong},
  year   = {2026},
  url    = {https://cosmos-sci.github.io}
}
```

## Image credits

<details>
<summary>The photographs and icons in the figures of this page</summary>

The figures are those of the paper, and every edited image in them carries the license of its original image.

- Rainbow over Unterer Rheinweg, Basel, Switzerland by Jules Verne Times Two (CC BY-SA 4.0, via Wikimedia Commons): the rainbow of the first figure, of the Visual Deduction figure and of the construction figure.
- A rainbow at sunset after rain in Gaziantep, Turkey.IMG 2448 by YG01 (CC BY 4.0), Skipton-on-Swale MMB 02 by mattbuck (CC BY-SA 3.0), After the rain - panoramio (9) by Juri Kowski (CC BY-SA 3.0), and Arc en Ciel Plage de Radès by Smailtn (CC BY-SA 4.0), all via Wikimedia Commons: the four observations of the first figure's induction panel.
- Rainbow over Shorncliffe-01+ by Sheba_Also 17.5 Mil + views (CC BY-SA 2.0, via Flickr) and Double-alaskan-rainbow by Eric Rolph at English Wikipedia (CC BY-SA 2.5, via Wikimedia Commons): retrieved images in the construction figure.
- Dew 2 by Michael Apel (CC BY 2.5), Phototropism by Tangopaso (CC BY-SA 3.0), and Cotopaxi volcano 2008-06-27T1322 by Gerard Prins (CC BY-SA 3.0), all via Wikimedia Commons, and ESA's PROBA-2 View of Europe's Solar Eclipse by NASA Goddard Photo and Video (CC BY 2.0, via Flickr): the examples figure.
- The icons, except the Wikipedia mark and the developers' logos beside the model names, are from the Kawaii Lineal color set by Magnific on [Flaticon](https://www.flaticon.com) and are used under the Flaticon free license, which requires this attribution. The COSMOS logo is assembled from the Saturn and Sparkles icons of the Lineal color set by Magnific on Flaticon. The developers' logos are from lobe-icons (MIT License), and each is the trademark of its owner.

</details>
