# State and prove a mathematical claim

Write the statement that a reader should be able to cite without consulting its proof. It must identify the space, allowed choices, and the precise sense of the conclusion. Then find the least obvious inference and explain which assumption makes it valid. Do not add computational commitments to an existence theorem.

| Claim | Required proof obligation |
| --- | --- |
| Existence, uniqueness, canonicity | Construct or establish the required object in the stated class. For uniqueness compare arbitrary candidates; specify equality, almost-everywhere equality or equality up to the stated transformation. Check independence from choices or naturality if claimed. |
| Equivalence, characterization, classification | State the two directions and establish their respective premises, or give a complete implication cycle. Check that invariants are preserved, separate classes, and attain the claimed values. |
| Construction, quotient, gluing | State source and target. Verify well-definedness under choice of representatives or coordinates. Identify the compatibility that permits global gluing; check both compositions of an inverse. |
| Bounds, best constant, equality | Fix the parameters and extremization domain. A family approaching a bound proves a supremum, not necessarily a maximum. Show attainment when claimed. Check equality conditions jointly and prove their sufficiency. |
| Negation, counterexample, obstruction | Negate the quantifiers without permuting them. Verify every hypothesis of a proposed counterexample. Failure of one proof or construction is distinct from falsity of the conclusion. Preserve weaker statements not refuted. |

Give a meaningful starting point. A failed direct argument can motivate an auxiliary definition, but do not invent a failed history. For induction, verify that deletion, restriction or recursion leaves the smaller instance in the required class. In an extremal counterexample proof state the minimal quantity, why the minimum is attained and why the transformation strictly decreases it.

## Check the converse

For a linear endomorphism P of a vector space V, idempotence gives
v = Pv + (v-Pv); the second term lies in the kernel, and P fixes its image. The intersection of the image and kernel is zero, so V is their direct sum. The direct-sum condition alone is insufficient: multiplication by 2 on the real line is a counterexample. Idempotence is equivalent to fixing every vector in the image. Make explicit which direction is used, and do not silently add a hypothesis to rescue the author's argument.

## Parameters, limits and probability

- Specify the space, topology or norm, and what converges. A subsequence bound does not automatically cover the sequence. At every exchange of limits with sums, integrals, derivatives or suprema, identify a sufficient theorem and verify its premises. A one-sided inequality need not be promoted to equality.
- Distinguish pointwise from uniform control: N(epsilon,x) is not N(epsilon). State the order and domain of parameter choices, dependencies of constants and comparison scales. For example, |R_m(t)| <= C(t)/m implies convergence at each fixed t if C(t) is finite; applying it to t_m requires C(t_m)/m -> 0. Check degenerate cases and endpoint denominators.
- Identify the probability space, conditioning, random source and whether samples are shared. An exceptional null set for each index need not be one common null set for an uncountable family. Countable unions are different. Distinguish equality of expectations, equality in distribution and almost-sure equality on a common space. Justify independence or conditional independence before using it.

## Return to the claim

At each interface substitute an actual object and state whether the next step is sensitive to the representative. If a later lemma depends on a particular choice made inside a preceding proof rather than the preceding conclusion, locate that choice or extract a reusable lemma. A short proof is enough when the reader can reconstruct a step directly from the explicit premises. If a reader would need to invent a hypothesis or guess a choice, restore the missing inference. Read [algorithm obligations](algorithms.md) only for claims that also promise an implementation or cost.
