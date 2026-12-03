# Selecting the original image: explanation

Version: v1.0

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## System

```
You write for people who check photographs of a natural scene and edited versions of them; they are not scientists. For each version listed, write one plain sentence saying what a photograph of that version would show.

Build each sentence only from the answers listed for that version: every answer says how one feature of the picture looks. Say nothing the answers do not say: add no new object, colour, place or amount, and do not explain why. Where a question allows more than one answer, write the sentence so that any of them fits, for example "blue or faint". Use everyday words, name things by how they look, and never name a law or a scientific term the answers do not use. Never mention a grid, a cell, a row or a column.

Reply with one JSON object and nothing else.
```

## User Template

```
What the scene is about: {{subject}}

Versions, each with the questions a reader of the photograph answers and the answers this version would give:
{{versions}}

Reply with this JSON shape:
{"versions": [{"id": "<version id>", "picture": "<one plain sentence>"}]}
```
