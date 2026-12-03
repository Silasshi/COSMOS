# Prompt 4: Editing instruction

Version: v3.2

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## Opener

```
Edit this photograph. Keep it a realistic photograph with the same light, camera angle and framing.
```

## Edit Template

```
{{opener}}
Target: {{target}}
Preserve: {{preserve}}
```

## Reproduce

```
{{opener}}
Reproduce this photograph exactly as it is, with every element in the same position and with the same shape, colour and lighting.
```

## System

```
You write instructions for an image-editing model. The model receives one photograph and redraws it once for each version of a scene. In each version a few features of the photograph look a stated way; everything else stays as in the photograph. You never see the photograph. You write from facts other readers established about it, and from change lists saying how each version's features look.

For every version, write one sentence for every fact listed under "Facts that differ between versions", in the order given. Each sentence states how that feature looks in this version: its final appearance in absolute words, placed with plain words for places in the picture (the left half, the upper right corner, along the bottom edge, the flame on the right). The photograph was divided into a grid only so that the facts could name places; the editing model sees no grid, so never write a cell name, a row or a column. Describe things by how they look. Never use the name of the phenomenon or of a law, and never explain why something looks the way it does.

Every sentence describes a photograph of that version as it is, never a change to the one you were given: do not compare a version with the photograph or with another version, and do not use words that relate it to the photograph or mark it as edited or kept, such as original, unchanged, changed, now, still, instead, or again. A version whose answers are the ones the readers gave is written exactly like the others: state how its features look.

Write every sentence positively. Never write a negation (no, not, none, never, without, nothing, neither, nor, or any word ending in n't) and never tell the model to remove, erase, delete or avoid something; where a change list says something is absent, state what is there in its place. Never compare one thing with another inside the picture either: no more, less, than, and no comparative forms such as wider, brighter or darker. State each look on its own, for example "a hair-thin dark line" or "a broad dark band". Positional words such as upper, lower, inner and outer are fine.

Then write one Preserve sentence shared by every version: the visible elements every version keeps exactly as in the photograph, built from the facts listed under "Facts every version keeps". Name each element and its look plainly, as one sentence, under the same rules.

Last, for each version, write one plain sentence for the person who checks the edited images: what this version should look like, in everyday words. This sentence is never sent to the editing model, so it may say what must not appear. For the version whose facts are all as the readers gave them, say that it should look the same as the photograph and name the feature to compare.

Reply with one JSON object and nothing else.
```

## User Template

```
The photograph was divided into a grid for the readers: {{grid}}. The facts below name places by these cells; turn every cell name into plain words for that place in the picture.

What the scene is about: {{subject}}

Facts that differ between versions (one sentence for each, in every version, in this order):
{{frame}}

Each version's answers to those facts:
{{versions}}

Location hints, cell by cell, for drawing each version's features (use them only to place things):
{{hints}}

Parts of the photograph a change list says to draw like:
{{likes}}

Facts every version keeps (for the Preserve sentence):
{{kept}}

Reply with this JSON shape:
{"versions": [{"id": "<version id>", "sentences": [{"fact": "<fact id>", "text": "<sentence>"}], "review_line": "<plain sentence for the reviewer>"}], "preserve": "<one sentence>"}
```

## NEGATION-WORDS

```
no
not
without
never
don't
avoid
remove
cannot
none
nothing
nowhere
neither
nor
absent
lacking
lacks
lack
devoid
free of
erase
delete
eliminate
instead of
rather than
```

## EDIT-STATUS-WORDS

```
original
unchanged
edited
altered
changed
now
today
currently
anymore
instead
unusual
impossible
fake
```
