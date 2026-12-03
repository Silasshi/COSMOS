---
kind: item-template
item: anomaly
version: 5.0
---

# Prompt 6: Anomaly

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## CONTEXT

```
Context:
[CONTEXT_ENTRIES]
```

## STEM

```
Question: Taking the image and the context above as true, is the scene shown in the image consistent with established real-world scientific laws?
```

## DEFINITION

```
Under the conditions the context specifies, the scene is consistent with real-world laws only if those laws would be expected to produce it and not merely permit it.
```

## OPTIONS

```
Options:
[OPTION_LINES]
```

## CONSISTENT

```
Yes, it is consistent.
```

## INCONSISTENT

```
No, it is inconsistent.
```

## CANNOT-DETERMINE

```
Cannot determine from the image and the context.
```

## RESPONSE-FORMAT

```
Respond in exactly this format, and nothing else:
<response><answer>...</answer><explanation>...</explanation></response>
Put only the letter of the chosen option inside <answer>, and three to five sentences explaining it inside <explanation>.
```
