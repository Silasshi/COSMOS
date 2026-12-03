# Prompts

Every prompt that a model receives in the construction and the evaluation of COSMOS. Each file holds its strings in `##` sections, one fenced block per string; code fills the slots and sends the result as written.

## The prompts printed in the paper's appendix

| Box | File |
|---|---|
| Prompt 1: Text-based derivation | `construction/b_deduction/prompt01-text-based-derivation.md` |
| Prompt 2: Image reading | `construction/b_deduction/prompt02-image-reading.md` |
| Prompt 3: Visual-based derivation | `construction/b_deduction/prompt03-visual-based-derivation.md` |
| Prompt 4: Editing instruction | `construction/c_generation/prompt04-editing-instruction.md` |
| Prompt 5: VLM as judge | `construction/c_generation/prompt05-vlm-as-judge.md` |
| Prompt 6: Anomaly | `evaluation/prompt06-anomaly.md` |
| Prompt 7: Law | `evaluation/prompt07-law.md` |
| Prompt 8: Form | `evaluation/prompt08-form.md` |
| Prompt 9: Anomaly with the oracle description | `evaluation/prompt09-oracle-description.md` |
| Prompts 10 and 11: Knowledge probe and observation probe | `evaluation/prompt10-11-probes.md` |
| Prompt 12: Anomaly with knowledge cueing | `evaluation/prompt12-knowledge-cueing.md` |
| Prompt 13: Judge, explanations of correct answers | `evaluation/prompt13-judge-correct.md` |
| Prompt 14: Judge, explanations of answers that keep the real-world form | `evaluation/prompt14-judge-real-world.md` |

## The other prompts

| Step | File |
|---|---|
| Phenomenon collection | `construction/a_collection/01-enumeration.md`, `02-observable.md`, `03-attributable.md` |
| Image retrieval and screening | `construction/b_deduction/expectation-sheet.md`, `image-screening.md` |
| Image reading, captions | `construction/b_deduction/caption-sentences.md` |
| Design | `construction/b_deduction/design.md`, `comparative-terms.md` |
| Instruction rewriting | `construction/c_generation/instruction-rewriting.md` |
| Causal chain shown to the human reviewers | `construction/c_generation/causal-chain.md` |
| Selecting the original image | `construction/human_review/selection-explanation.md` |
| Question design | `construction/d_questions/check-vocab.md`, `distractors-and-context.md`, `option-wording.md` |
| Evaluation settings | `evaluation/candidate-laws.md`, `verdict.md` |
| Multi-turn setting: the first page and the page titles | `evaluation/multi-turn.md` |
| Judges and oracle description: the parts of the answer key and the description that code writes | `evaluation/answer-key.md` |
| Check of the real images | `evaluation/real-image-audit.md` |

The parts of `causal-chain.md` and `selection-explanation.md` written for the human reviewers in their own language are replaced by the placeholders `rl` and `<rater text>`.
