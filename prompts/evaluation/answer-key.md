---
kind: item-variant
item: answer-key
version: 1.0
---

# Answer key

Each `##` section below holds its string in a fenced block, sent to a model as written; slots are filled by code. The strings are the parts of the oracle description and of the judges' answer key that code writes.

## NOT-CLEAR

The words the oracle description gives an answer that the original image does not read clearly.

```
not clear in the photograph
```

## JUDGE-IMAGES text

```
You are not shown the image. The answer key below states exactly what it shows.
```

## JUDGE-IMAGES images

```
Two images are attached: first the image the respondent saw, then the real-world image of the same scene. The answer key below states exactly what each shows; where it and your own reading differ, follow the answer key.
```

## DIFFERENCE

```
- [QUESTION] In the real-world scene: [REAL]. In this scene: [THIS].
```

## NO-DIFFERENCE

```
- (the target questions do not tell the two scenes apart; see the last step of the derivation)
```

## COUNTERFACTUAL

```
Image [K]: the law takes this form: [FORM]
Where it differs from Image 1:
[DIFFERENCES]
```
