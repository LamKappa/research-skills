# Writing a mathematical paper that a reader can verify

Use the parts that match the task. These are editorial criteria for a mathematical argument. The [optional TeX layout](paper-style.md) and [scoring rubric](rubric.md) are separate. A paragraph edit can end after the first check below. An entire paper needs a path from the stated problem to the final guarantee.

## 1. Preserve the claim

State the original question, the strongest claim in the current draft and the evidence that supports it. Keep conditional results conditional. A missing justification merits a concrete question or a narrower supported statement. A recovery step missing only from an excerpt calls for the rest of the source.

For any rewrite, compare the old and new sentences in both directions. Check the order of choices, domain, quantifiers, witness identity, signs, endpoints, units, simultaneous events and costs. Test a boundary input where the difference matters.

> **Ambiguous.** If each pair can meet, choose a time that suits everyone.
>
> **Checkable.** Suppose a finite nonempty collection of groups each supplies one nonempty closed bounded interval on the same time axis. If every pair of intervals intersects, the greatest starting time belongs to every interval.

The first sentence drops the interval hypothesis. The three sets {1,2}, {2,3} and {1,3} satisfy the pairwise condition and have no common member. In the second sentence, every group starts by the greatest start and must finish at or after it. If the intended task covers arbitrary sets, present the counterexample and label the interval result as a special case. See [more worked edits](worked.md).

## 2. Make the opening informative

- Choose a title that identifies the result at its actual strength. Distinguish an optimum value from a recovered optimizer and an experiment from a theorem.
- In the abstract give the problem, why it is hard or useful, the model when it affects the guarantee, the result and one operation that makes it possible. Include the benchmark and the condition most likely to invalidate a comparison.
- In the introduction identify the closest comparable result and the first step it cannot supply. Separate results inherited from prior work, changes since an earlier version and genuine additions. Back a priority claim with evidence.
- Use a small instance or picture when it exposes the obstacle. Revisit the opening after writing the proof. Ask someone to reconstruct the strongest promise using just the title and abstract.

See [opening and contribution](opening.md) for short and long versions.

## 3. Give the statement a complete meaning

Specify the input domain, representation, feasibility conditions, output type and benchmark. State who sees each input and when. Make promises, randomness, precision, allowable failure, common witnesses and parameter ranges explicit. Retain conditions on strictness, ties and empty cases at the point where they matter.

For algorithms, explain how to obtain the actual answer. Include preprocessing, output recovery, peak storage, numbers that must fit in memory and any outside calls in one consistent cost model. Use [models and resource bounds](algorithms.md) for detailed checks. In a nonalgorithmic paper, replace those checks with the relevant existence, uniformity, regularity or limiting hypotheses.

## 4. Build and expose the proof

Work backward from the last inequality or construction. Identify the lemma needed at each use and list its inputs, premises, conclusion and substitutions. Then write forward in the order a reader can check. Show the first difficult operation before naming a large abstraction. Use descriptive labels that survive reordering.

| At this point | What the reader should be able to do |
| --- | --- |
| New definition | Give a legal example, an excluded case, its type and where it will be used |
| Lemma application | Recover the actual substitution, hypothesis sources, shared objects and direction |
| Case split or sum | Check exhaustiveness, overlaps, multiplicity and all exceptional terms |
| Iteration | Trace initialization, preservation, termination and any accumulated error |
| Final step | Substitute the proved quantities and recover the original claim with the promised constants |
| Appendix | Find the exact argument needed and the route back to the main text |

Avoid “clearly” at a point where a direction, equality or order of operations is doing real work. If a proof is too long for the body, give its key construction, the statement used and an exact appendix reference. See [manuscript structure](manuscript.md) and [notation and pseudocode](notation.md).

## 5. Tie the evidence to its claim

Locate each prior result by version and theorem, page or equation. Explain the part being borrowed and verify its premises. Separate a cited statement from a result derived here. Preserve credit and the actual role of people and tools. Keep confidential evidence out of a shared copy.

For computational work identify the checked inputs, coverage, arithmetic and unverified remainder. For a formal result trace the mathematical claim through the definitions to the exact declaration and back. State any mismatch, remaining implication or extra assumption. A numerical example can reveal a mistake without proving the general case. See [formal and computational evidence](verification.md).

## 6. Test the finished copy

1. Follow the main theorem to its most distant support and return. Reconstruct the hardest step without filling a missing premise from memory. For a long manuscript, separate a [first reading from a dependency check](readers.md).
2. Inspect figures, pseudocode and tables against one small input. Aim for a reader who can follow the cases in grayscale and check a boundary without guessing how an arrow or endpoint is defined.
3. Trace the changed statements and every downstream use. The [source checker](checks.md) helps locate structural changes. Review the proofs even if their statements are unchanged. If a reading copy was requested, use the [production checks](production.md) on that copy.
4. In a [revision](revision.md) give each objection a decision, reasoning, old and new locations and the exact recheck. Scores and review conclusions stay attached to their original versions.
5. Report the status of the mathematical reasoning, sources, computations, formal coverage, presentation and disclosures separately. Record what is still open. Keep [attribution and handoff](interfaces.md) distinct from submission approval.

The [worksheet](../assets/worksheet.md) is available if these decisions need to survive a handoff.

## Route the argument to the claim

For an existence theorem or characterization, prioritize the independent statement, proof direction, coverage and return to the original mathematical object; do not invent algorithmic claims or rate the absence of experimental evidence as a defect. For computational or experimental claims, inspect the actual model, error and denominators. See [mathematics](mathematics.md), [experiments](experiments.md), and [English prose](english.md). A local correction can remain local; a full review should test the least obvious inference, not merely its exposition.
