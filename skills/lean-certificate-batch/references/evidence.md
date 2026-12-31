# What the binding leaves to the project

For the full requirements, read [the public standard](../standard/CertificateRules.v1.0.md). A [record template](../assets/batch-record.md) and a [worked Lean proof](../examples/packing/walkthrough.md) are available.

Before computation, write the exact input domain, theorem and required outputs independently of the proposed checker. Retain the batch ID, source digests, policy version and the project's toolchain and dependency locks. Keep each item's original key and units.

| Question | Evidence to locate |
| --- | --- |
| Which cases are required? | A derivation of the complete obligation set from the theorem, including empty and boundary cases |
| What does the checker accept? | The predicate, decoding conventions and a soundness result that turns acceptance into a mathematical statement |
| Which cases were actually checked? | An index for the blocks, exact endpoints, missing or repeated cases, failed attempts and the final coverage argument |
| Does the result reach the target? | An explicit implication from the checked facts to the original conclusion, including any reduction or limiting argument |
| What was trusted? | The actual build, relevant declarations and transitive axiom audit compared with the permitted list |
| What did the run cost? | Separate measurements of generation, import, checking and the final proof. Distinguish cold and cached measurements |

For a finite grid, a check at sample points gives no automatic guarantee between them. Explain how each cell, endpoint, discontinuity and equality case is covered. A numerical bound also needs justified rounding direction and valid denominator signs.

Preserve the same binding across retries of one batch. If the underlying input, target or policy changes, establish whether the project treats that work as a new batch. Do not modify a frozen record to make an old result fit a new target.
