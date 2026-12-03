---
kind: item-variant
item: multi-turn
version: 1.0
---

# Multi-turn

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code. The first page is followed by the main setting's reply format; a question page is followed by the text of the main setting on that image.

## FIRST-PAGE

```
Scene

Please answer on your own. Do not search the web, use AI tools or ask anyone.

Each question is on its own page. Answer it, then press Next. Please do not go back to change an answer once you have moved on.

[NAME]
[FEATURE].

Do you know this phenomenon?

Options:
A. Yes, I know it.
B. No, I do not know it.
```

## PAGE-TITLE

```
Image [N], question [K] of 3
```
