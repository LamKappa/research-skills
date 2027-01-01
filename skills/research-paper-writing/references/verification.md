# Connect the paper to Lean and computational evidence

## Start with two independent statements

Write down the mathematical problem before reading the name of the candidate theorem. Specify the objects, encoding, quantifiers, fixed parameters, permitted information, outputs and cost model. Choose a small input that distinguishes two plausible readings. If only the formal declaration is available, label the target as reconstructed from code. The intended problem still needs confirmation.

Next, expand the actual formal statement. Inspect relevant definitions, implicit instances, coercions, defaults and representation conventions. Separately trace the supporting lemmas, external inputs, reflection checks and assumptions that the proof uses. Names and imports help locate an argument. Evidence for the dependency closure needs an actual inspection or an appropriate report. Check separately advertised auxiliary claims even if they lie outside the main theorem's closure.

Identify the precise problem version, manuscript and appendix, formal revision, dependency lock, compiler and reviewed artifacts. Record what was actually built or replayed. A different build can leave specific sentences unverified.

## Establish the direction that supports the paper

Trace an arbitrary original input through four steps.

1. Give a legal formal representation of that input.
2. Derive the formal hypotheses from the original conditions.
3. Decode the formal result to a feasible original output, preserving the required inequality.
4. Recover the claimed running time and space in the same model and for the same program.

Prove the reverse implication too if claiming equivalence. Check the order of “there exists a fixed algorithm” and “for every input.” A correctness proof for one program cannot establish another program's joint correctness and resource guarantee.

For a concrete example, suppose the formal statement yields $10c(A)\le 17c(F)$ for every feasible $F$. To specialize to the integral optimum, verify that an optimum in that class exists and is attained, that the units agree and that $A$ is feasible. Substitute an optimal $F$ without dividing by its cost. Infeasibility handling, construction time and a bound against a fractional relaxation remain distinct questions.

In the paper, present the invariant, inputs, conclusion and use of each mathematical module. Keep the premises and exhaustive cases carried by implementation details. A list of tactics rarely tells a reader how the proof works.

## Track evidence clause by clause

Record separately whether you located a declaration, examined its expanded type, inspected a matching build, audited transitive assumptions, checked the connection to the original statement or reproduced an exact run. Give a basis and a scope for each. A type check cannot establish the others. See [Lean's proof validation guide](https://lean-lang.org/doc/reference/latest/ValidatingProofs/) when that distinction matters.

An independently established paper proof can go beyond the formalized part. Say which clauses it supports. Conversely, if a formal theorem is stronger, show its specialization to the claim being made. Recheck the links after changing statements, definitions, names, proofs or dependencies.

## Explain a computation certificate

A writing task uses the existing records. It does not authorize starting another batch, changing the policy, rebuilding a project or altering a frozen receipt. If a separate request does authorize new work, follow the project's policy. Where available, `lean-certificate-batch` can bind a fresh batch to its current rules or replay an existing one. The writing workflow has no runtime dependency on that skill.

Give the reader a path from the original obligations to the conclusion. Explain how the input is decoded, what each key denotes, which units apply, what acceptance implies and how the required cases are covered. Separate the following questions.

- Which exact cells, rows, intervals and endpoints were checked?
- Which lemma makes each local check sound? Does another conclusion follow separately from the same premise?
- What handles uncovered rows, discontinuities, one-sided limits, equalities or points between grid values?
- Which invariant connects neighboring blocks, and how do local estimates produce the final global bound?

Select a tight constraint or unusual boundary case. Give its key, original inputs, exact substitution, rounding direction and final slack. Recount disjoint classes when presenting a total. Keep different tie rules or enumeration orders visible when claiming agreement with a particular implementation.

If the evidence only says a checker accepted one input, state that. A soundness result can justify the corresponding instance on its documented domain. Missing coverage or a missing bridge remains a separate obligation. A hash supports byte identity. It cannot fill in a mathematical implication.

When reporting performance, hold the target and trust assumptions fixed. Separate generation, import, checking and the final derivation. Distinguish cold builds from cache reuse. A faster certificate check alone does not change the complexity of the underlying algorithm.

## Separate proof-only and computation obligations

For pure mathematics, verify bottom-level types, operations, equality conventions and implicit instances; identify the direction between independent informal specification and formal theorem that actually supports the paper. Claim equivalence only with both directions. A computational result needs an independently specified input, valid encoding, decoded feasibility, correct cost direction, and the actual resource-model bridge. A name, import list or tool success message does not establish this correspondence.

For an authorized new certificate batch, use the project's actual approved and versioned certificate standard; the separate public certificate-batch skill is an optional resource if separately installed. A writing-only task neither runs the checker nor starts or resumes jobs. A finite grid covers a continuous domain only after valid interval/endpoint/one-sided-limit arguments. Identify which row keys, windows, and parameter endpoints were checked. Parallel conclusions from one premise are not logically dependent on one another.

Show one reproducible difficult row, with input recovery, exact substitution, rounding direction and positive margin if needed. Explain how blocks combine, which invariants hold and how the checked local result yields the target. A demonstration row is not coverage of a full table. Account separately for generation, import, kernel checking and the bridge; distinguish cold and cached runs. Improving the checker's time is different from improving the original algorithm's time. See [experiment reporting](experiments.md).
