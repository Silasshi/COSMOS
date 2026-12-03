---
kind: item-template
item: form
version: 5.0
---

# Prompt 8: Form

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## INSTRUCTION

```
Assume that the image faithfully shows a scene. The world it shows either follows all scientific laws as they operate in the real world or differs from the real world in exactly one scientific law, while all other laws operate as they do in the real world. The context specifies the conditions of the scene, and any conditions not specified should be assumed to be ordinary for such a scene in the real world.
```

## STEM relation-modification

```
Question: Taking the image and the context above as true, in the world shown in the image, how does [Y] depend on [X]?
```

## TERMS ordered-x

```
In the options below, "it" means [Y] and "the variable" means [X].
```

## CASES binary-x

```
Case (1): [X_ONE].
Case (2): [X_TWO].
```

## STEM variable-modification

```
Question: Taking the image and the context above as true, in the world shown in the image, which variable does [Y] depend on?
```

## STATEMENT relation, ordered x

```
monotonic-increasing: It keeps increasing as the variable increases, across the values in the scene.
monotonic-decreasing: It keeps decreasing as the variable increases, across the values in the scene.
constant-level: It stays at one level for every value of the variable, still switched on.
constant-null: It is switched off for every value of the variable: [NULL].
single-peak: It is largest at an intermediate value of the variable, smaller at both ends.
single-valley: It is smallest at an intermediate value of the variable, larger at both ends.
step-up: It is low below some value of the variable and high above that value.
step-down: It is high below some value of the variable and low above that value.
saturating-increase: It increases as the variable increases and then levels off at a fixed ceiling.
saturating-decrease: It decreases as the variable increases and then levels off at a fixed floor.
```

## STATEMENT relation, binary x

```
monotonic-increasing: It is greater in case (2) than it is in case (1).
monotonic-decreasing: It is greater in case (1) than it is in case (2).
constant-level: It is the same in case (1) and case (2), still switched on.
constant-null: It is switched off in case (1) and case (2): [NULL].
```

## STATEMENT variable-modification

```
[VARIABLE].
```

## NOTA

```
None of the above.
```
