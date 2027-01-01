# Build the paper from its argument

## A working outline

Choose one reader and one task they should be able to perform after reading. For example, a reader might explain why two benchmark solutions cannot be mixed, then recover the guarantee. Use only the relevant parts of the [worksheet](../assets/worksheet.md).

1. Start with one valid input, the available information, a legal output and the objective. Find a small example that isolates a failed inference. If none is known, locate the last supported step of the existing argument.
2. Write the main theorem precisely. Fix the quantifiers and resource bounds. Mark which conclusions hold together, which come from separate constructions and which are alternatives.
3. Sketch the proof in a few sentences. Say what each step supplies, what is still missing and what the next construction or estimate adds. End by substituting the quantities into the original objective.
4. Identify the nearest comparable work, the tools actually borrowed, the novel argument and any outstanding conditions. Give a locator for each major claim.

Try reproducing the argument up to the first difficult equality with the manuscript closed. If the outline yields only the name of a technique, fill in the missing operation first.

## Extract a proof from an earlier draft

Follow every use of a claim backward from the conclusion. Include unnumbered dependencies hiding behind “similarly,” “clearly,” a limiting argument or an order visible only in a figure. Record each use separately with its actual substitutions and the source of its hypotheses. Different applications can use different parts of the same lemma.

Draft an interface for the hard lemma. Give the inputs, joint witness, premises, output and downstream use. If two charges are bounded using one tree, the lemma must preserve that tree. Two separate numerical inequalities can lose precisely the common object the next step requires. Remove unneeded strengthenings only after checking every use.

Prove a shared construction once, at the first logical point where it is needed. Give separate instantiations when parameters change. If several branches share a decomposition, establish the decomposition before analyzing the costs of each branch. Similar variable names are insufficient evidence of shared reasoning.

For a suspected cycle, distinguish unfolding a definition, mutual induction and a genuine circular dependence. In an induction give the shared invariant, decreasing measure and base cases. In a circular proof identify the first edge without independent support.

## Write in the order the reader needs

Most readers benefit from the problem, the precise result, the obstacle and the decisive idea before the full technical development. A lemma may be used before its proof when its statement and proof location are explicit. Give an abstraction a mathematical purpose before defining its fields. Start a new paragraph when the task switches from construction to contradiction or accounting.

Place a condition before its first use. State whether “all” ranges over candidates, selected objects or the objects touched by one operation. Explain which decision a local quantity controls. A contradiction needs reasons for both incompatible facts. For instance, injectivity does not imply that a particular vector maps to zero.

For each appendix argument, give a location in the main text, the exact version needed and the implication that returns to the main proof. A reader should be able to follow the principal argument without guessing what the appendix supplies.

## Test a simplification

Try the change on a copy. Remove an intermediate name, combine repeated estimates or separate a construction from its analysis. Then reconstruct the proof forward from its independent premises. Check nonemptiness, equality cases, signs, strictness, limits, rounding, uniformity and dependencies of hidden constants.

When moving or combining statements, keep stable labels or an old-to-new map. Mark statements as retained, restated, split, combined, moved or withdrawn. Equal label counts can hide a missing hypothesis. Recheck old summaries that may still describe a weaker result as the strongest available one.

Retain the simpler version only if the reader can still recover the argument under the same assumptions. If a premise fails, give the exact gap, a conditional statement or the supported special case while keeping the original question visible. Finish with an [independent reading of the opening](opening.md).

## Choose a paper-sized argument

For a short mathematical note, one carefully stated proposition, construction, estimate or counterexample can be enough. Give the original question and the result early, then explain where the new proof changes the reasoning. A survey can compare results under a common definition and illustrate the distinction; it need not fabricate a theorem, novelty claim or open problem. A composite paper should separate theoretical evidence, implementation and experimental observations, then state the genuine interfaces between them. Removing a numerical figure should not destroy the reader's ability to identify which theorems have proofs.

At each proof interface retain the shared witness and all constraints downstream actually uses. Two individually attainable inequalities do not guarantee one shared witness attaining both. Follow dependencies to unnumbered uses, limits and diagrams. When integrating drafts distinguish exact reuse, paraphrase, split, merge, appendix move and withdrawal. Preserve anchors or give a mapping; unchanged label counts do not certify unchanged semantics. See [mathematical proof obligations](mathematics.md).
