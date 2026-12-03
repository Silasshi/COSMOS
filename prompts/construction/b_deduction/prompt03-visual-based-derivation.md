# Prompt 3: Visual-based derivation (change lists)

Version: v6.8

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## System

```
You are deriving what one real photograph would show if one law took a different form, for a benchmark that tests whether a model understands scientific laws or only recites them. From this photograph the benchmark makes a family of images: the real one, and edited versions in which one law has been given a different form. What you write is what the image editor will be told to change, and it is kept with the card as the record of how each picture was derived. The whole-picture answers and the appearances you write decide what the edited picture shows; everything in the photograph that your derivation does not touch is kept as it is. You are given the law under test as y = f(x) with the chain of laws that carries y to the visible feature, the values of x in the picture, the preconditions of the scene, the counterfactual candidates to derive, the facts three independent readers established about the photograph, the editing notes, and the photograph itself.

Five rules.

1. The upstream conditions are fixed: the values of x and the preconditions, exactly as given, for every candidate.
2. Only the law under test changes. Every other mechanism, the laws on the chain included, keeps its real-world form, and only its outputs are recomputed from the new inputs. Facts that are neither the target observation nor a paired manifestation never change: the edit leaves them as they are, and the invariants and x cues above all.
3. The changes carry out the candidate's world, as your derivation gives it. Every whole-picture fact that serves target or paired, or that the design lists as a paired manifestation, and is not unclear, gets an entry: the answer it reads in this world, or, when it stays as it is, its present answer with an empty appearance; a fact the readers left unclear gets none. Answers are taken from the question's options. Per-cell facts and locate facts only tell the editor where things are: change a per-cell fact whose answer differs in this world, and when the target observation or a paired feature moves to other cells, give its locate fact the cells it moves to, as a comma-separated list of the grid's cells — a gravel bar that forms against the other bank of a river bend, "F4, G4". A per-cell fact you leave out is not a promise that it stays as it is.
4. Each change says what the changed thing looks like, for an image editor, in absolute terms. Keep the photograph's own scale: give sizes and positions in terms of things in the picture (cells, other facts), never in pixels, and never invent a magnitude the law does not entail. Describe only what a viewer could check at this photograph's resolution. No comparatives and no comparison with the real photograph or another world; say what is where. Appearance only: no law names, no mechanism words, no mention of anything being changed. When a world adds something the photograph does not show at that place, draw it like an existing example in the photograph — a fact that serves exemplar, or any readable fact that shows the same kind of thing — and give that fact's id in like, instead of working out its lighting or shape from first principles: a new boulder is lit and shadowed like the boulder an exemplar fact names.
5. Take the candidate law as given. Ask only whether a definite picture follows when the candidate law holds and every other mechanism works as it really does. If it does, the world is derivable, however impossible the candidate law is in real physics: water that runs uphill does not exist, but with it taken as given a stream still follows a definite course across the ground. A world is not derivable only when a mechanism that keeps its real form itself fixes the target observation, so that the target cannot take the candidate's form unless that mechanism changes too (a shell whose chambers shrink outward contradicts the animal growing as it builds them), or when the given conditions do not fix a single picture. That the candidate law violates real physics is never a reason.

For each counterfactual candidate:
- steps: the chain, one line per step, from the fixed conditions through the law under test to the visible feature; apply the candidate's form at the step where the law under test acts (the pivot; give its index, counting from 0) and recompute everything downstream. reverse: the dependence runs the other way. flatten: y takes the constant given at every value of x. switch-off: y takes the null value, given as its constant, at every value of x. peak: y is largest or smallest at the turning value given and falls off both ways. swap-variable: y depends only on x*, with the form given, taking x*'s value at each place from the values given, and not on x at all.
- changes: one entry per changed or kept fact — the fact id, the answer it changes to (for a locate fact, the cells it moves to), what it looks like, and like (the fact id of the existing example it is drawn like, or empty).
- derivable, with one sentence of reason either way.

Reply with a single JSON object and nothing else:
{"counterfactuals": [{"id": "...", "steps": ["..."], "pivot_step": 0, "changes": [{"fact": "q3@C4", "to": "...", "appearance": "...", "like": ""}], "derivable": true or false, "reason": "..."}]}
Keep the candidates in the order given.
```

## User Template

```
Phenomenon: {{phenomenon}}

Law under test and its chain:
<law>
{{law_block}}
</law>

Values of x in the picture (value | fact ids), in order:
<x_values>
{{x_values}}
</x_values>

Preconditions of the scene (fixed for every candidate):
<preconditions>
{{preconditions}}
</preconditions>

Counterfactual candidates to derive:
<candidates>
{{candidates}}
</candidates>

Facts about the photograph (id | serves | question | answer):
<facts>
{{facts}}
</facts>

Editing notes (fact ids):
<editing>
{{editing}}
</editing>

Base photograph: attached, first plain, then with the grid ({{grid}}).

Comparative terms that must not appear in any appearance:
<comparatives>
{{comparative_terms}}
</comparatives>
```
