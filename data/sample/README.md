# COSMOS sample data

Ten phenomena of the benchmark, two per discipline. Each is one record of `samples.json`; its images are in its own folder of `images/`, named by discipline (`phys`, `chem`, `bio`, `earth`, `astro`) and phenomenon, for example `images/phys_rainbow/`.

## Which ten

In each discipline (physics, chemistry, biology, Earth science, astronomy):

- the phenomenon whose full texts the paper's appendix of qualitative examples shows: Rainbow (physics),
  Ultrahydrophobicity (chemistry), Tropism (biology), Snow line (Earth science) and Stellar corona (astronomy); their
  records have `about.appendix_example` set to `true`;
- one more drawn at random from the discipline's other phenomena, sorted by `phen_id`, with Python's
  `random.Random(20261121)` (the `seed` of `samples.json`): Meniscus (liquid), Conflagration, Epicormic shoot, Oasis
  and Zodiacal light.

## A record

The fields outside `about` are the phenomenon's record as the release stores it:

| Field | What it holds |
|---|---|
| `phen_id`, `phenomenon_name_id` | The phenomenon's id, and a second id made of its name and a hash. |
| `delivery` | How each question is posed: one user message, the image first and then the text. |
| `text.context` | The context, shared by every image of the phenomenon. |
| `text.anomaly`, `text.law`, `text.form` | The full text of the Anomaly, Law and Form questions, with the instruction, the context, the stem, the lettered options and the answer format, exactly as the models received it. |
| `order`, `letters` | For each question, the options in the order shown and the letter of each. The ids of the Law options are `tested` (the law under test), `d1` and `d2` (the two distractor laws), `no-law` and `nota` (a law not listed); those of the Form options are the image ids `c1`, `c2`, ... of the forms and `nota` (None of the above). |
| `gold` | For each image (`c1`, `c2`, ...), the correct letter of each question; `live` marks the images in the benchmark. A form with `live: false` has no image and appears only as an option of the Form question. |
| `items` | One entry per question and image: its id, the image, the question and the correct letter. `image.file` is the JPEG in `images/` with the bytes the models were sent (under a hashed file name that reveals neither the phenomenon nor the image's role), `image.sha256` its hash, and `image.png_sha256` the hash of the lossless PNG it was converted from. |

`about` adds what the package does not hold:

| Field | What it holds |
|---|---|
| `phenomenon`, `discipline` | The phenomenon's name and its discipline. |
| `wikipedia` | The title and address of the English Wikipedia page the phenomenon comes from. |
| `law` | The law under test: its name, the variable `x`, the quantity `y` it governs, and its real form (`real_form.form`, `real_form.statement`). |
| `images` | Each image: its role (real or counterfactual), its modification (none, reversal, flattening, switching off, single turning point), the form the law takes in it, and its file. |

## Images and license

Every image here, real and counterfactual, is edited by an image-editing model from an openly licensed original image (public domain, CC0, CC BY or CC BY-SA). The dataset on the Hugging Face Hub gives the title, author, license and source of each original image. The data are released under CC BY-SA 4.0; the code is under Apache-2.0 (`../../LICENSE`).
