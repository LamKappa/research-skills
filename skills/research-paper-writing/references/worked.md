# Four edits that preserve a mathematical claim

## Replace “clearly” with the missing step

A draft says that the earlier jobs compatible with the current job “clearly form a prefix.” Earlier by start or by finish time? If jobs are ordered by start time, a long job can overlap the current one while a later, shorter job has already finished.

> Sort the positive-duration, half-open intervals by finish time. For $j<i$, we have $s_j<f_j\le f_i$, so job $j$ cannot start at or after the end of $i$. Disjointness is therefore equivalent to $f_j\le s_i$. Since the finish times are ordered, precisely a prefix satisfies this inequality.

The [teaching manuscript](../examples/intervals.tex) and [claim map](../examples/intervals.json) carry the lemma through value computation and recovery of original identifiers. The classical recurrence is discussed in [Kevin Wayne's Dynamic Programming I, slides 7–10 and 17–18](https://www.cs.princeton.edu/~wayne/kleinberg-tardos/pdf/06DynamicProgrammingI.pdf). The slides use positive weights. The example permits signed weights and the empty set and proves both cases directly. It makes no novelty claim.

Check the figure as a reader would. Job 1 ends at time 2 exactly when job 3 begins, giving $p(3)=1$. The negative fourth weight leaves $F(4)=F(3)$. Backtracking visits positions 5, 3, 1 and 0 and emits the original identifiers 3, 5 and 4. Changing endpoint conventions or allowing zero duration requires rechecking the lemma.

## Preserve the output trigger

A draft returns a witness only for nonzero total weight. Two distinct solutions of weights 2 and −2 cancel, despite both existing. If $m_k$ counts solutions and $w_k$ sums their weights, a precise revision is possible.

> For each target $k$, return $m_k$ and $w_k$. Whenever $m_k>0$, also return one pair of original indices, even if $w_k=0$.

Check that the actual implementation branches on existence. Prose alone cannot repair a program that branches on the signed sum.

## Limit a claim to the certificate's reach

Suppose a checker accepts every listed grid point in one row. A decoding lemma recovers the two quantities placed on opposite sides of the inequality. A separate soundness lemma establishes that inequality at each permitted grid point. Both use the checker's result. One need not follow from the other.

Describe the exact row, domain and prerequisites. State separately what remains to connect other rows, cover points between grid values and establish a global bound. Checking a certificate faster does not establish a faster underlying algorithm.

## Borrow exposition without losing the result

One draft separates feasibility for every random seed from an expected-cost bound. Another provides a stronger expectation analysis for the same program but blurs those two guarantees. Use the first draft's explanation and the second's analysis after checking the input, program, probability space and endpoints of the argument. Identify which statement the existing formal build actually covers. A stronger number without its derivation remains unverified.

## Try a request

- Use `$research-paper-writing` to rewrite the two sentences after the theorem. Preserve the notation, quantifiers and parameter range.
- Use `$research-paper-writing` to turn this declaration and problem statement into a proof outline. Identify the missing implications and leave the build untouched.
- Use `$research-paper-writing` to compare the three introductions, then write a merged opening that preserves the strongest supported guarantee.
- Use `$research-paper-writing` to draft a response to R2.1 through R2.3. Cite the old and new locations and check the effect on the appendix.

## A proof-centered note without an algorithm

The [midpoint manuscript](../examples/midpoint.tex) and [claim map](../examples/midpoint.json) show a bounded real function on a nonempty set. Instead of assuming a point attaining maximal error exists, ask which centered closed intervals contain the range. The exact error is half the range width plus distance from the midpoint of the infimum and supremum. The unique minimizer follows immediately. The identity function on (0,1) explains why an unattained supremum matters. A constant function gives the degenerate case. The note promises no finite input, evaluation oracle or runtime. Use the [proof rubric](../assets/panel-math.json), with no penalty for missing implementation or experiments. The result is a teaching example, not a novelty claim.

The [A4 interval-scheduling example](../examples/intervals-a4.tex) demonstrates the newer template; its [claim map](../examples/intervals-a4.json) is supplied. The original interval-scheduling example remains unchanged so that the earlier synthetic review still binds to the intended bytes. Reconsider any actual review on changed manuscript bytes.
