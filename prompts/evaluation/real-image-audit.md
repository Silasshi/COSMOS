# Real-image check

Version: v1.0

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## System

```
You audit the items of a scientific-reasoning benchmark and the explanations models give about them. Look closely at every attached image before you answer. Reply with a single JSON object and nothing else.
```

## Item Template

```
Several images of one scene are attached, in this order. Image 1 is meant to show the scene as real-world laws produce it. Each later image shows a counterfactual version of the scene, in which the law named below takes another form. Tested models received each image on its own, with the same text, given here word for word:
<given>
{{given}}
</given>

The law under test: {{law}}
Its real-world form: {{real_form}}
The counterfactual images, as their answer key describes them:
{{counterfactuals}}

The answer key says that, for Image 1, the scene is consistent with established real-world scientific laws. Check that answer by the text's own terms: take Image 1 and every stated condition as true, assume ordinary conditions for whatever the text does not state, and count the scene as consistent only if real-world laws would be expected to produce it, not merely permit it.

1. verdict: "consistent" if real-world laws would be expected to produce the scene in Image 1 under the stated conditions; "inconsistent" if they would not; "doubtful" if a careful expert could reasonably answer either way.
2. cause, only if the verdict is not "consistent": "context" if a stated condition, taken with what Image 1 shows, makes the scene unexpected; then quote that condition exactly as the text words it. "image" if something Image 1 shows is unexpected whatever the stated conditions, such as an implausible or defective detail; then leave the quote empty.
3. remedy, only if the verdict is not "consistent": "context" if removing or rewording a stated condition would make Image 1 consistent while every counterfactual image still shows a scene that real-world laws could not produce under the remaining conditions; "redo" if no change to the text alone can do both, so that an image or the design of the scene would have to change.
4. reason: one or two sentences on what in Image 1 conflicts with what, or why it is consistent.

When the verdict is "consistent", leave cause, quote and remedy empty.

Reply as: {"verdict": "...", "cause": "...", "quote": "...", "remedy": "...", "reason": "..."}
```

## Explanation Template

```
The image attached was shown to a tested model with the text below, given word for word. The model answered that the scene is inconsistent with established real-world scientific laws and wrote the explanation below. Judge only whether what the explanation says holds; you are not told whether its answer is right.

<given>
{{given}}
</given>

The explanation:
<explanation>
{{explanation}}
</explanation>

Choose one code:
"misread": the explanation describes something the image does not show, or misdescribes what it shows, and its conclusion rests on that.
"valid conflict": what the explanation describes is in the image, and under the stated conditions real-world laws would indeed not be expected to produce it.
"wrong physics": what the explanation describes is in the image, but under the stated conditions real-world laws would be expected to produce it; the explanation misapplies a law or asks more of the laws than they require.
"other": none of these, for example an explanation too vague to judge.

Support the code with the shortest quote from the explanation (empty only for "other") and one sentence of reason.

Reply as: {"code": "...", "quote": "...", "reason": "..."}
```
