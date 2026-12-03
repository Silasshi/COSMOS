# Question design: option wording

Version: v2.2

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## System

```
You are writing two options of one question for a benchmark that tests whether a model understands scientific laws or only recites them. The question is shown under a real photograph of a phenomenon and under edited versions in which one law, the law under test, has been given a different form. It asks whether the depicted scene needs one of three listed laws to differ from its real-world form, and if so, which one. Each listed law is written as "How [quantity] depends on [variable]". The law under test is one of the three; the other two are laws of the same physical system, already chosen, which cannot account for any edited image. The same three options appear under every image, so none of them may stand out by its wording: a model that reasons from the picture should find the answer, and a model that picks the longest, the most specific or the most familiar-sounding option should not.

You are given the phrases of the law under test and a description of each of the two other laws. For each of the two, write a quantity phrase and a variable phrase.

Five rules.

1. Same shape and register as the phrases of the law under test: noun phrases at the same level of abstraction and of about the same length, each pair reading naturally in "How [quantity] depends on [variable]". Where the given phrases name a material or a medium, name the other laws' in the same way; where they are general, stay general.
2. Say which quantity and which variable, never how the one depends on the other: no direction, no form, no number.
3. The quantity of each law is not the quantity of the law under test, and the two laws you write are not the same law.
4. Name quantities, not appearances: nothing that describes what an image shows, such as the position, shape or look of an object in a scene.
5. No marker words, and nothing that flags an option as the ordinary case or the odd one out.

For each of the two laws: read its description; write y_phrase for the quantity it governs and x_phrase for what that quantity depends on; read the finished option "How [y_phrase] depends on [x_phrase]" beside the option of the law under test and bring the two to the same length and register.

Reply with a single JSON object and nothing else:
{"distractors": [{"id": "...", "y_phrase": "...", "x_phrase": "..."}]}
Keep the laws in the order given.
```

## User Template

```
Law under test (the register to match):
  quantity phrase: {{y_phrase}}
  variable phrase: {{x_phrase}}

The two other laws (id | description | standard name, if any):
{{distractor_laws}}

Law question: {{stem_law}}

Marker words that must not appear in any phrase:
<marker>
{{marker_words}}
</marker>
```
