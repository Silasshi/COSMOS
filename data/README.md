# Data

COSMOS is hosted on the Hugging Face Hub as [`Yuhongshi/COSMOS`](https://huggingface.co/datasets/Yuhongshi/COSMOS), one row per image: 639 phenomena, 1,641 images (639 real, 1,002 counterfactual) and 4,923 questions, three per image. A phenomenon has one real image and at least one counterfactual image.

```python
from datasets import load_dataset

cosmos = load_dataset("Yuhongshi/COSMOS", split="test")
row = cosmos[0]
print(row["image_id"], row["image_role"], row["form_answer"])
print(row["form_question"])        # the full text a model receives with the image
```

The dataset card describes every column, and `docs/data_schema.md` relates a row to the files the construction steps write. `cosmos-eval hub-run` reads the dataset directly (`docs/evaluation.md`).

## Naming

Questions are `anomaly`, `law` and `form`. An image id is `<phenomenon_name_id>-<candidate_id>`, for example `rainbow-f196c183-c2`, and a question on it adds the question: `rainbow-f196c183-c2-form`. `phenomenon_name_id` names a phenomenon by its title and a hash; `phen_id` (`phen-00001`) is its id in the pairing table.

## Sample

`sample/` holds ten phenomena, two per discipline, with their images, and a README that explains each field. It needs no download.

```python
import json
samples = json.load(open("data/sample/samples.json", encoding="utf-8"))["samples"]
rainbow = next(s for s in samples if s["about"]["phenomenon"] == "Rainbow")
print(rainbow["text"]["form"])
```

## Schema

The fields of every record are in `docs/data_schema.md`; the licences in `docs/licenses.md`.
