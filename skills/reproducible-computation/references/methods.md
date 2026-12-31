# Choosing how to calculate and check a result

| Request | Method | What to verify |
| --- | --- | --- |
| Exact integers or counts | Simplify, estimate bit length, then use arbitrary precision or a trusted specialist tool | Boundary cases, a small independent enumeration, an invariant or a separate formula |
| Rationals and symbolic expressions | Preserve fractions or symbolic structure and record nonzero assumptions | Substitute into the original equation. Check cancellations and branches |
| Numerical solutions | Record precision and the stopping rule. Include ill-conditioned examples | Scale, conditioning and residuals. Repeat at higher precision when warranted |
| Sampling and simulations | Record the generator, seed, sample count and sampling scheme | Separate sampling error from systematic bias. State the assumptions behind intervals |
| Rigorous bounds | Use a proved bound, outward rounding or a checkable certificate | Rounding rules, domain coverage and exceptional cases |

## External tools

Confirm the selected tool's version with a small calculation. Keep the exact input and units. Check that the engine evaluated the intended expression. When the requested tool is unavailable, describe which quantities an alternative computes equivalently and what remains unchecked.

## Long runs

Split the domain into disjoint pieces. Estimate cost near the start, middle and end. Preserve the completed ranges and their input and code digests. After a timeout, establish the state of earlier work before restarting it. Claim full coverage only when the actual blocks reconstruct the entire domain.

Include cases that expose boundary mistakes, such as an empty set, a repeated value, an exact threshold or a short final block. For a random trial, describe the sampled scope. A general claim still needs an argument or checkable evidence covering every case.
