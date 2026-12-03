# Licenses

## Code

All code in this repository, including the prompts in `prompts/`, is released under the Apache License 2.0 (`LICENSE`).

## Data

The dataset (the images, the question texts and their metadata) is released under CC BY-SA 4.0, with the attribution of every original image in its rows and in its attribution file. The reason is the images and the text it builds on:

* **Original images** enter the benchmark only if their source declares public domain, CC0, CC BY or CC BY-SA. The licence is read from the source's own structured field (Wikimedia Commons, Openverse, iNaturalist), or, for a local image, from the SPDX identifier of a licensing record that also names the page where the licence can be checked. NonCommercial and NoDerivatives licences never pass, and a licence that cannot be read is a rejection. NASA items count as public domain under the NASA media usage guidelines only when nothing in the item names another rights holder. The licence of every original image is on its record (`original_image.license`, `license_short`, `license_evidence_url`, `author`, `title`, `credit`, `source_url`).
* **Real and counterfactual images** are edits of an original image made by an image-editing model. They are adaptations of the original image, so a CC BY-SA original passes its ShareAlike condition on, and the release as a whole is shared under CC BY-SA 4.0. Attribute an image to the author named on the record of its original image, give its licence and link, and say that it was modified.
* **Text from Wikipedia**: phenomenon names, the quoted sentence that names the variable, and the facts of the phenomenon card derive from English Wikipedia pages, which are CC BY-SA 4.0. The page of each phenomenon is `source_url` in `pair.csv`.
* **Model-written text** (the phenomenon cards the contexts and laws derive from, the distractor laws and the option wordings) is written by language models and carries the dataset's licence.

## Models

The replies of the evaluated models and the images made by the image-editing model are outputs of commercial and open-weights models and remain subject to the terms of the provider that served them: the developer's API terms for the Anthropic, OpenAI and OpenRouter channels, and the licence of an open-weights model for its weights. Running the evaluation or the construction yourself means using your own keys under those terms; the repository ships no key.
