---
name: research-paper-writing
description: "Turn existing mathematical or theoretical algorithmic results into a paper. Use for proof exposition, semantic edits, manuscript restructuring, explaining Lean or certificate evidence, scoring a manuscript, comparing drafts and drafting responses to reviewers."
license: MIT OR Apache-2.0
---
# Write a mathematical paper

Establish the intended reader, exact version and allowed source material. Preserve the manuscript's language, notation and genre unless the author asks for a change. Keep three things distinct throughout the work. What does the original problem ask? What does the draft claim? What do the available proofs and evidence actually support?

Deliver the requested prose first. If a proof is missing, identify the precise gap or state the necessary condition. A missing detail in one excerpt leaves the rest of the manuscript unknown.

[Writing standard](references/writing-standard.md) · [Editable A4 TeX template](assets/paper.tex) · [15 proof criteria](assets/panel-math.json) · [27 algorithm criteria](references/rubric.md) · [Worked reviews](references/panel.md)

All writing and scoring guides are included. Use them directly without software. Optional checks require Python 3.11 or later and its standard library. Only typesetting the TeX examples requires a TeX installation.

## Choose the smallest useful workflow

**One sentence or paragraph.** Read the passage, its definitions and directly dependent sentences. Track the objects, quantifier order, premises, conclusion and costs. Read the revision back in both directions. Check negation, units, indices, ties, references and whether separate guarantees have become simultaneous. A fraction of a set becomes a sampling probability only under the appropriate distribution. If one run achieves two resource bounds, retain when the program is chosen and the shared worst-case qualifier. Correct an actual error with evidence. If the author requested final prose alone, return just that prose. A small edit rarely needs a build or a full review.

**Abstract, introduction or main theorem.** Read [opening and contribution](references/opening.md). Separate comparable prior work, the authors' previous version and the current contribution. A reader of the abstract alone should recover the task, its significance, the guarantee and one substantive move.

**Pure mathematics, a short note or an exposition.** Read [mathematical statements and proofs](references/mathematics.md). Match the proof obligations to the actual type of claim; do not require an algorithm, numerical experiment or long-paper scaffolding if none is claimed.

**Full manuscript or structural revision.** Work backward through [the argument](references/manuscript.md), then present it in the order a reader needs. For algorithmic work check [models and costs](references/algorithms.md). Revisit the opening after the proof is stable. For a long paper consider [two complementary reading tasks](references/readers.md).

**English and equations.** Use [English mathematical prose](references/english.md), in particular read the display with the sentence before and after it. The optional literal check can flag a possible continuation, not decide grammar.

**Notation, pseudocode, tables or appendices.** Check [objects, units and execution order](references/notation.md). Distinguish information available to a program from quantities used only in the analysis.

**Scoring one draft.** Choose the [15-item proof rubric](assets/panel-math.json) for a proof-centered manuscript or the [27-item algorithm rubric](references/rubric.md) for algorithmic claims, then use the [single-review or panel procedure](references/panel.md). Set the reading scope and record a judgment and evidence for each applicable criterion. To reproduce a filled example, run this command from the skill directory.

```sh
python3 -IB scripts/panel.py --single --standard --root examples \
  --paper A=intervals.tex --vote intervals-review.json
```

The sample reading scores 92.78 with a question still open. A number summarizes the entered judgments. It cannot settle a disputed proof.

**Comparing or combining drafts.** Match the mathematical claims before choosing individual passages. See [draft comparison](references/comparison.md) and the optional [paired scoring procedure](references/panel.md). Existing scores stay attached to the copies actually reviewed.

**Numerical and experimental claims.** Read [numerical estimates and experiments](references/experiments.md). Distinguish a rigorous finite bound, observation, population estimate and general theorem. Use evidence already available rather than launching jobs.

**Lean or computation certificates.** Write the target independently, then inspect the [connection between claims and evidence](references/verification.md). Give readers an argument they can follow without operating a proof assistant.

**Revision, errata or responses.** Keep the reviewed version fixed while evaluating objections. Use [review and revision](references/revision.md). Cite each comment number and both old and new locations. State what was checked again.

**Figures, TeX and submission copies.** Start with the [generic A4 single-column template](assets/paper.tex) and [portable layout](references/paper-style.md) when no format is specified. See [production](references/production.md) and [read-only checks](references/checks.md). From this skill directory, inspect the teaching manuscript without running TeX.

```sh
python3 -IB scripts/papercheck.py --root . \
  --tex examples/intervals.tex --map examples/intervals.json --brief
```

## Before returning the draft

Restate the strongest promise implied by the title, then by the abstract. Trace each to the theorem, final proof step and relevant appendix or artifact. Reconstruct the least obvious step with its actual hypotheses. Distinguish prior contributions, new work, human and AI contributions, and unverified claims. Report the review actually performed. A writing request alone gives no authority to submit, publish, modify a frozen artifact or initiate a computation.

[Worked edits](references/worked.md) · [Optional worksheet](assets/worksheet.md) · [Scope and handoffs](references/interfaces.md) · [Method credits](references/sources.md)
