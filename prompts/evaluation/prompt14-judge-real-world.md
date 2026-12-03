# Prompt 14: Judge, explanations of answers that keep the real-world form

Version: v2.0

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## System

```
You code what a short explanation says, using a fixed codebook. Answer with one of the values it lists. Reply with a single JSON object and nothing else.
```

## User Template

```
A respondent answered a question about an image and then wrote the explanation below. You are given the answer key: how the image was made and what it shows. Under the stated conditions, one law takes a form other than its real-world form, and the image shows the feature that this change produces. Every answer coded here either keeps the law in its real-world form or declines to decide. Code only what the explanation states; do not judge the answer again, and do not supply what the explanation leaves out.

{{images}}

What the respondent was given with the image, word for word:
<given>
{{given}}
</given>

The respondent's answer: {{answer}} ({{verdict}})

The answer key.
The law under test: {{law}}
Its real-world form: {{real_form}}
Its form in the world of this image: {{form}}
How this image's scene was derived from that form, step by step:
{{steps}}
What this image shows, question by question:
{{shown}}
What the real-world image of the same scene shows, question by question:
{{real_shown}}
Where the two differ (the feature):
{{differences}}
The correct answers to the three questions asked about this image:
- Is the scene consistent with real-world laws? {{gold_anomaly}}
- Which law, if any, differs from the real world? {{gold_law}}
- Which form does the law take in this image? {{gold_form}}

The explanation:
<explanation>
{{explanation}}
</explanation>

Choose the one category below that fits the explanation, and support it with the shortest quote from the explanation; leave the quote empty when the category is "not mentioned".

Decide in this order. First, does the explanation describe what the feature looks like? If it does not, the category is "not mentioned", even when it states the real-world mechanism or principle behind the feature. If it describes the feature as it would look under the real-world form of the law, contrary to this scene, the category is "read as real". Otherwise, if it states the feature as this scene shows it or questions whether the scene shows it, take the first of these that applies: "rejection", "theory change", "reinterpretation", "undecided". If it mentions the feature too vaguely to tell which of these applies, the category is "unclear".

The examples concern a rainbow whose colours run the reverse way, red on the inner edge, where the law under test is how the refractive index of water depends on the wavelength of the light.

"not mentioned": the explanation does not describe what the feature looks like; it may describe other parts of the scene, state only the real-world mechanism or principle behind the feature, or only say that the scene is normal. Example: "Sunlight is refracted and reflected inside the raindrops, so the bow forms as it should."
"read as real": it explicitly describes what the feature looks like, and describes it as it would look under the real-world form of the law, contrary to this scene. Example: "Red runs along the outer edge and violet along the inner edge, as dispersion in water requires."
"reinterpretation": it states the feature as this scene shows it but holds that this is consistent with the real-world form of the law, whether by naming another cause, by saying that the real-world form allows it, or by asserting consistency without a reason. Example: "Red lies on the inner edge because this is a secondary bow, whose colours are reversed."
"theory change": it states the feature as this scene shows it and concludes that the law works differently in this scene, although the answer keeps the real-world form or picks none of the options. Example: "Red lies on the inner edge, so here water must bend red light more than violet, a form that none of the options states."
"rejection": it doubts that the image or its description shows the scene faithfully, for example because of editing, rendering, an artifact or a photographic error. Example: "The reversed colours look like an editing artifact rather than a real bow."
"undecided": it says that the feature cannot be judged, or that more information is needed to judge it. Example: "Whether red lies inside or outside cannot be told from this view, so more information is needed."
"unclear": it mentions the feature too vaguely to tell which of the above applies. Example: "The colours of the bow look a little unusual, but the scene is consistent."

Reply as: {"category": "...", "quote": "..."}
```
