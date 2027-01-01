# Algorithms, models and resource bounds

## State the contract

| Part | Check explicitly |
| --- | --- |
| Input | Object count and encoding length, precision, signs, indexing, repetitions, loops or parallel objects, promises and supplied witnesses |
| Information | When data arrive, what decisions are legal, tie order, preemption, and what an adversary observes |
| Output | Existence, decision, value, a solution, all answers or all witnesses. Include infeasibility, ties and original identifiers |
| Guarantee | Benchmark, inequality direction, additive term, zero optimum, randomness and the event on which the claim holds |
| Resources | Peak space, output storage, preprocessing, query costs, bit width, random bits and failure handling for the same run |
| Scope | Quantifier order, endpoints, rounding, parameter regimes, asymptotics and dependencies of constants |

Compress notation for the title and abstract while preserving the model. A real-arithmetic decision algorithm and a finite-word algorithm that also returns a witness may answer different questions. Avoid ranking them by a single exponent.

## From executable steps to a guarantee

1. Define the state and what must be shared. Give initialization, legal actions, empty choices, ties and termination. For “take the best candidate,” specify the finite scan, available subroutine or permitted oracle. Keep choices available only to the analyst out of the pseudocode.
2. Prove local feasibility, the invariant and progress. A recurrence needs a complete partition of cases, a construction for every transition, an evaluation order and a recovery algorithm. An injective encoding alone leaves the cost of decoding open.
3. Return to the global objective using the same input, history, benchmark and random outcomes. Account for mutually exclusive choices, compatible savings and double counting. In minimization first write the guarantee without dividing by the optimum. Handle the zero case. A lower bound from a relaxation and an integral optimum play different roles.
4. Derive the parameterized resource expression before substituting parameter choices. Count preprocessing, states, work per transition, precision, communication, decoding and output. Charge repeated operations to objects and bound how often each is charged. For space, count simultaneously live tables, stack frames, buffers and outputs.

## Stress-test the model

**Graph optimization.** Individual replacements can each preserve a connection yet jointly destroy it. Trace one demand through the combined change. Distinguish charges per path from charges per distinct original edge. Give the lift from a compressed graph and its cost direction.

**Queries and aggregation.** A decision for one target differs from counts and witnesses for every target. Preserve duplicate keys when they contribute multiplicity. A zero signed sum can hide many solutions. Check index endpoints, sentinels, overflow, tie rules and how a block answer recovers original positions. Separate bit costs, fixed-word instructions and exact arithmetic.

**Parameter dependence.** State which parameters measure magnitudes and which measure the number of bits. A pseudopolynomial bound does not become polynomial in input length by renaming a variable. For rounding, compression or padding show both feasibility maps, accumulation of loss and the time needed to recover an original solution.

**Online decisions.** Draw the information timeline. Knowing locations in advance differs from learning each location on arrival. Indistinguishable prefixes require the same decisions for the same random bits. For a fixed input sequence, a guarantee in expectation over internal randomness can coexist with feasibility for every seed. Neither establishes the cost guarantee for every seed.

## Check literature twice

**Comparison.** Record the search scope and date when it matters. Open the relevant paper, correction and fixed version. Compare the output, model, randomness, resources, parameter ranges and minimum input size. If two bounds cross, identify the regimes. Limit priority claims to the evidence actually checked.

**Dependency.** At each use, record the original theorem or page, variable mapping, premises and required conclusion. Distinguish direct application, specialization, extension, combination, inspiration and background comparison. Prove any additional implication. A self-contained reproof still needs attribution.

For instance, a per-query expectation may be inadequate for a simultaneous guarantee over adaptively chosen queries. Check how failures are combined and whether repetitions and validation fit in the resource bound.

## Additional model checks

For data structures and streams give initialization, updates, queries, output, passes and initial terms in an amortized bound; distinguish a single-operation worst case from a total bound. Parallel claims separate work and depth. In an algorithmic reduction, give the cost of all construction, oracle calls with actual instance sizes and decoding, retaining bit length and parameters. A hypothetical speedup must contradict the assumption for the whole reduction rather than a convenient isolated term.

For graph algorithms verify simultaneous feasibility after a shared choice, original edge accounting, lift back from contractions, and postprocessing costs. For target sums distinguish decision, per-target counts, weights, and witnesses; a zero signed sum is not absence of witnesses. For min-plus convolution specify index ranges, sentinel, overflow, ties and retrieval of original witnesses. For capacity-constrained item selection distinguish capacity, value, number of items and encoding length; pseudopolynomial in a numeric parameter is not polynomial in its bit length. For online algorithms state the reveal timeline, admissible action, indistinguishable prefixes and adversarial/randomness model; a guarantee in expectation is not a pathwise cost guarantee.

For random guarantees, fix the adversary or input, specify the probability space, and distinguish per-query events from simultaneous success over queries. The union bound needs no independence; amplification and conditioning may. State feasibility on every run where claimed. A comparison with an integer optimum, an LP bound, or a fixed heuristic is not interchangeable. Prefer an undivided inequality for zero-optimum instances.
