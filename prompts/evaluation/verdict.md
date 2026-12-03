---
kind: item-variant
item: deduction-and-verdict
version: 1.0
---

# Verdict

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## U2-LEAD

```
Imagine a scene that shows the phenomenon called "[NAME]", in a world that differs from the real world in exactly one scientific law, while all other laws operate as they do in the real world. The context specifies the conditions of the scene, and any conditions not specified should be assumed to be ordinary for such a scene in the real world.
```

## U2-LAW ordered-x

```
In this world, the law that differs is how [Y] depends on [X]. It takes this form: [STATEMENT] Here "it" means [Y] and "the variable" means [X].
```

## U2-LAW binary-x

```
In this world, the law that differs is how [Y] depends on [X]. It takes this form, where case (1) is [X_ONE] and case (2) is [X_TWO]: [STATEMENT]
```

## U2-QUESTION

```
Question: Taking the context and this law as true, what would the scene look like? [TASK]
```

## U2-ABSTAIN

```
Cannot determine from the context and the law.
```

## VERDICT

```
The scene shown in the image is inconsistent with real-world laws. The one law that differs from its real-world form is how [Y] depends on [X].
```
