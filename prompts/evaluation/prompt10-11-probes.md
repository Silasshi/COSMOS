---
kind: item-variant
item: probes
version: 1.1
---

# Prompts 10 and 11: Knowledge probe and observation probe

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## P1-LEAD

```
Imagine a real-world scene that shows the phenomenon called "[NAME]". All scientific laws operate as they do in the real world. The context specifies the conditions of the scene, and any conditions not specified should be assumed to be ordinary for such a scene in the real world.
```

## P1-QUESTION

```
Question: Taking the context above as true, what would the scene look like? [TASK]
```

## P1-ABSTAIN

```
Cannot determine from the context.
```

## P2-QUESTION

```
Question: What does the scene shown in the image look like? [TASK]
```

## P2-ABSTAIN

```
Cannot determine from the image.
```

## TASK-ONE

```
Answer the question below.
```

## TASK-SEVERAL

```
Answer each of the questions below.
```

## QUESTION

```
[N]. [QUESTION]
[OPTION_LINES]
```

## FORMAT-ONE

```
Respond in exactly this format, and nothing else:
<response><answer>...</answer><explanation>...</explanation></response>
Put inside <answer> the letter chosen, in the form "[EXAMPLE]", and three to five sentences explaining it inside <explanation>.
```

## FORMAT-SEVERAL

```
Respond in exactly this format, and nothing else:
<response><answer>...</answer><explanation>...</explanation></response>
Put inside <answer> the letter chosen for each question, in the form "[EXAMPLE]", and three to five sentences explaining them inside <explanation>.
```

## EXAMPLE-LETTERS

```
XYZWVU
```
