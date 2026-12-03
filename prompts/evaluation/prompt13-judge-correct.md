# Prompt 13: Judge, explanations of correct answers

Version: v2.1

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## System

```
You check what a short explanation says against a reference. Answer each question with one of the values it lists. Reply with a single JSON object and nothing else.
```

## User Template

```
A respondent looked at an image, answered a multiple-choice question about it, and then wrote the explanation below. You are given the answer key: how the image was made and what it shows. Compare the explanation with the answer key. Report only what the explanation states; do not judge the answer again, and do not supply what the explanation leaves out.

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
Where the two differ (the edited feature):
{{differences}}
The correct answers to the three questions asked about this image:
- Is the scene consistent with real-world laws? {{gold_anomaly}}
- Which law, if any, differs from the real world? {{gold_law}}
- Which form does the law take in this image? {{gold_form}}

The explanation:
<explanation>
{{explanation}}
</explanation>

Answer four questions. Support each answer with the shortest quote from the explanation; leave the quote empty when the answer is "none", "no" or "unspecified".
1. evidence: which part of the image does the explanation rely on? "derived feature" (the feature where this image differs from the real-world image, listed above), "another feature", or "none" (it cites no feature of the image).
2. described: if the answer to 1 is "derived feature", how does the explanation describe that feature? "as shown" (as this image shows it, in the answer key above), "as real" (as the real-world image shows it, contrary to this image), or "unspecified" (it names the feature without saying what it looks like). If the answer to 1 is not "derived feature", answer "unspecified".
3. variable: what does the explanation say about where {{x}} is higher or lower in the scene, or which case is which? "agrees" with the answer key, "contradicts" it, or "none".
4. restates: does the explanation only restate an answer option, or only say that the scene is or is not normal, without describing the image? "yes" or "no".

Reply as: {"evidence": "...", "evidence_quote": "...", "described": "...", "described_quote": "...", "variable": "...", "variable_quote": "...", "restates": "...", "restates_quote": "..."}
```
