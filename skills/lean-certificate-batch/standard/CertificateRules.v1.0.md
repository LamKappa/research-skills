# Lean computation certificates · Public standard v1.0

A certificate is data offered in support of a precise mathematical claim. A generator may use search, numerical methods or heuristics. The final theorem must follow from the original hypotheses, a verified connection between the data and the original problem, and a Lean proof that the concrete check succeeds.

This standard applies to finite enumeration, reflection, numerical bounds and batches of computational proofs in Lean 4. It is independent of any particular repository, machine or scheduler. Adopt it explicitly for new work. A frozen batch keeps the rules under which it began.

**How to read this standard.** Requirements marked **must** govern a claim of compliance. Requirements for a particular technique apply only when using it. Suggestions marked **may** or **consider** are engineering choices. A project may require a stricter trust policy. Record any deviation instead of silently changing the rules.

## 1. State the theorem before designing the checker

Start from the problem statement and an independent specification of the desired result. Write down the input representation, quantifier order, explicit assumptions, parameter ranges, units, required precision, output and costs. Identify what must hold simultaneously for the same witness, execution or random outcome.

Distinguish a fixed instance, all instances in a finite domain, a discretized model and the original continuous problem. Separate existence, feasibility, quality of a bound and computational complexity. Proving one part leaves the others open unless an explicit argument connects them.

For original input `x`, let `D x` be the required indices, `P x i` the intended assertion and `Goal x` the frozen target. A proposed certificate `c` must pass three separate tests.

1. **Data correspondence.** Derive `D x` from the original input independently of the proposal. Establish that each decoded entry refers to its original key, object, quantities, units and context. If the problem fixes a table, tree, order or byte string, check that exact object. If a witness is existential, a different witness is allowed only after proving all constraints imposed on it by the original statement.
2. **Soundness.** Prove that for every legal input and proposal, acceptance implies every required assertion. A conservative checker may reject some valid proposals. Claim equivalence only after proving the converse.
3. **Bridge to the goal.** Prove that the checked assertions imply the promised output and guarantee. Use the original hypotheses. A solver's status, digest, sample agreement or the desired conclusion itself cannot stand in for a missing premise.

A common proof shape is the following schematic Lean fragment. `sound` and `finish` are general results proved separately.

```lean
theorem certified (h : H input) : Goal input :=
  finish input h (sound input witness h (by decide +kernel))
```

The first check may instead return a stronger statement that already includes the bridge. Close the concrete equality in Lean. Keep large computation on closed data. Prove general results about parameters before substituting large constants.

### Establish an independent list of obligations

Before optimization, enumerate the named final theorems, direct parent obligations, leaf checks, original indices and downstream consumers. Preserve that list outside the generator. The review must reject missing or duplicate obligations and accidental empty acceptance. When the original domain is empty, prove that fact from the input.

For an exact certificate, preserve its required order, parameters and tree shape. For an existential certificate, report any changed witness and verify the original predicate again. A successful leaf check, a verified parent and the final theorem answer different questions. Report which ones have been established.

## 2. Freeze the batch and the trust boundary

For each new batch, read the complete approved document. Record its version and byte digest before generating or checking evidence. Reuse that binding for shards, retries and resumed work in the same batch. If its historical policy cannot be recovered, report the gap and leave the batch unchanged. A new active version never updates an old receipt.

Record enough information to rebuild the exact work.

| Item | Required evidence |
| --- | --- |
| Problem and scope | Original statement and corrections, independent target, root names, index ranges, assumptions and remaining obligations |
| Environment | Exact Lean version and compiler revision, toolchain selector, dependency lock or explicit absence of external dependencies, plugins and relevant options |
| Inputs and sources | Generator identity when used, input and certificate digests, ordered source manifest, imports, per-block parameters and entry points |
| Trust | Policy version and digest, audit procedure and digest, permitted axioms, observed transitive axioms for each root, module coverage |
| Execution | Commands, exit codes, positive results, failures, retries, artifact identities and a downstream import |
| Review | Who checked which version, what they independently reproduced, evidence locations, remaining uncertainty and recovery procedure |

Use project-relative paths in portable records. Keep private locations, reviewer identities and confidential data in approved storage. A digest binds bytes to a known reference. It does not authenticate the reference or establish that the file represents the intended input.

### Default axiom ceiling

This profile permits only `propext`, `Quot.sound` and `Classical.choice`. These are a ceiling. If the earlier proof of a root used fewer axioms, a trust-preserving replacement must use a subset of that root's previous dependencies. In particular, an axiom-free result must remain axiom-free. Do not compare only unions across many roots.

Reject proof gaps, `sorryAx`, new axioms, axioms introduced by native decision procedures and all other unapproved dependencies. Do not deliver `native_decide` or `decide +native` as evidence under this policy. External or native runs may help find data or measure speed when clearly labeled. The final acceptance proof must be checked by Lean's kernel within the recorded assumptions.

Inspect every root with `#print axioms`. Also audit all declarations in each owned module, including unused helpers, wrappers and generated data. Use a separate file that imports the reviewed modules. The [companion audit command](CertificateAudit.lean) accepts an explicit, nonempty list of modules and theorem names. Its report covers the declarations visible through those imports. The reviewer must check the list against the independent source manifest, including any hidden or separate module facets. Uninspected material remains outside the reported scope.

In a separate Lean file, import the audit module and the compiled project modules. For example, after replacing the names below with actual imports and roots, a review could take this form.

```lean
import CertificateAudit
import MyProject.Result

#print axioms MyProject.sound
#print axioms MyProject.certified
#certificate_audit modules [MyProject.Checker, MyProject.Result]
  roots [MyProject.sound, MyProject.certified]
```

Compare the complete result with the independent scope. Treat a missing root, an extra module outside the reviewed set or a failed audit as a reason to investigate before accepting a batch. See the [Lean proof validation guide](https://lean-lang.org/doc/reference/latest/ValidatingProofs/) for the differences between elaboration, kernel checking and validation of an intended claim.

For each theorem, inspect the *statement* through the definitions, instances, coercions, representations and relevant opaque or inductive objects that determine its meaning. For the *axiom* check, follow proof bodies transitively. Check for an altered domain, an extra premise, a vacuous hypothesis or a checker that always returns true. A clean axiom report alone cannot catch a change of meaning.

## 3. Make coverage explicit

Give each obligation a key containing every field that changes its meaning. The same row number in a different table, mode, endpoint or authorization context may be a different obligation. Check the order or prove a permutation with the right multiplicities. A count alone cannot distinguish a duplicate from an omitted row.

For blocks covering the half-open range $[a,b)$, require the first start to equal $a$, each end to equal the next start, and the final end to equal $b$. Check range membership, order and validity of each boundary. Show how an empty or singleton domain is represented. Handle a short final block and prove that padding contributes no extra claim.

For a stateful computation, pass the exact final state of one block to the next and prove the connecting invariant. Never reset a state merely because a file boundary was convenient. Define what malformed commands, truncated data, leftover input, out-of-range keys, early exit and exhausted fuel do. Reject any mismatch or prove explicitly why ignoring it preserves the result.

For a continuous conclusion, prove the interval represented by each discrete check. Cover open and closed endpoints, singularities, switches, one-sided limits and equality cases. When using adjacency, first establish that the previous key belongs to the grid. A finite sample cannot exclude a dip between points. A vertex comparison needs a proved interpolation or monotonicity argument on the correct cell.

### Required negative controls where applicable

Exercise empty, singleton, first and last positions, all-equal values, extreme differences, a single invalid last entry, overflow, omission, duplication, reordering, a swapped table, inconsistent units, an altered cache and an incorrect boundary state. For each case state what should happen and why. If multiple witnesses are legitimate, an alternative valid witness can be accepted. Negative controls test engineering behavior. They do not replace general soundness.

## 4. Numerical obligations

### Exact arithmetic and rounding

State the unit of every fixed-point quantity. For a comparison encoded as

$$
L_i = o_i + s_i a_i,\qquad R_i = o_i + s_i b_i,
$$

the two sides must share the same offset and scale for that index, with $s_i>0$. Prove the representation equations and nonnegativity before converting signed values to naturals. Check that natural subtraction cannot truncate a relevant negative result. Zero denominators, lost signs or saturating subtraction can otherwise produce a false positive.

When clearing denominators prove the sign of every multiplier, reversing the inequality for a negative multiplier. Replace a strict comparison by a one-step separation only on a proved common lattice.

For rounded values, establish both enclosing directions. To prove $a\le b$, it suffices to show $\operatorname{upper}(a)\le\operatorname{lower}(b)$. A negative coefficient swaps the bounds. A divisor interval must exclude zero. If bounds overlap, refine the interval, increase precision or use an exact method. Record accumulated error. A sufficient rounded test need not be an equivalence.

### Guarded packed comparisons

For an ordered list of $n$ independent integer comparisons, let $H=2^w$ and $R=2H$. Store the first lane in the least significant position. Prove $0\le a_i,b_i<H$ for **every** lane. Define

$$
A=\sum_{i=0}^{n-1}a_iR^i,\quad B=\sum_{i=0}^{n-1}b_iR^i,\quad
G=\sum_{i=0}^{n-1}HR^i.
$$

Then $H+b_i<R$ and $1\le H+b_i-a_i\le 2H-1$. Adding $A$ back to the sum of lane differences gives exactly $G+B$. Thus natural subtraction does not saturate, and the guard bit of lane $i$ is set exactly when $a_i\le b_i$. After proving the packing and bit-extraction identities, the Lean test `((G + B - A) &&& G) = G` represents the conjunction of all comparisons.

For a packed input, also prove the word length, initial guard bits, highest unused bits, valid tail mask, lane order and correspondence to original indices. Bound each intermediate partial sum or scaled product. The final word length alone cannot rule out an earlier carry. Multiplying two packed words usually introduces cross terms. A decoder that takes a caller-supplied length can truncate a variable-length stream even if the reported output length is correct.

### Compact signed fractions

A short exact expression may represent a rational by $(u-v)/d$ with $u,v,d$ natural and $d>0$, interpreting subtraction in the integers. For a second triple $(p,q,e)$, comparison becomes $ue+qd\le pe+vd$. Multiplication uses positive terms $up+vq$, negative terms $uq+vp$ and denominator $de$. Prove these identities and denominator conditions before use. Estimate worst-case bit growth under repeated products, repeated squaring and long folds. Normalize at block boundaries only through proved equalities.

## 5. Reduce work only through proved structure

Count legal original keys, state transitions, distinct function inputs and uses for which sharing has been justified. Record the checks removed, the premise checks added and the mathematical obligations retained. Any unsupported optimization must fall back to the proved path or remain open. Do not strengthen the user's hypotheses to make a shortcut work.

| Structure | Method worth trying | Proof still needed |
| --- | --- | --- |
| Shared algebraic derivation | Prove it once, instantiate on the data | Domain, signs, exceptional branches and every application |
| Irregular finite branches | A small structurally recursive Boolean checker | Soundness for every accepted input, progress and coverage |
| Repeated table addresses | Normalize the key or share a proved lookup | Equality on all reachable addresses, including padding |
| Short fixed fuel | Specialize a bounded number of steps | Preserve early exit, branch order, empty cases and overlong suffixes |
| Repeated exact rational costs | Clear denominators or reuse checked integer columns | Scale, positivity and the correct inequality direction |
| Independent lanes | Compare in bounded packed blocks | All intermediate bounds, lane decoding and original keys |
| Ordered intervals or grid cells | Use a proved envelope or endpoint rule | Seams, validity regions, strictness and the entire domain |
| Import-heavy small modules | Group adjacent blocks | All named roots, downstream imports and incremental rebuild cost |

### Sharing and caching

Before using a cached value, establish an invariant equating it to the original expression. A key may need the input, operation, table, mask, mode, coordinates, coefficients, units, rounding direction, starting state, history, fuel, encoding, checker revision, dependencies and toolchain. Share the proved value while retaining the original permissions and offsets at every use.

For two weighted charges, a common total width alone is insufficient. Show that the weighted quantity and each corresponding increment agree before combining sums. Keep each side's cap or other separate constraint. Adjacent endpoints may change meaning at a mode, table or curvature switch.

A generator, macro or elaborator may propose a page of values. Prove the decoder's lookup equation for all reachable indices and then prove the consumer sees the same result, with its original mask, offset and state. A large literal, precomputed table or successful cache hit is not a proof. Measure source reading, serialization, export and replay as well as reduction.

### Affine and piecewise bounds

For a partition $x_0\le\cdots\le x_k$ and an affine function $f$, the trapezoidal sum is exactly

$$
\sum_{j<k}(x_{j+1}-x_j)\frac{f(x_j)+f(x_{j+1})}{2}
=(x_k-x_0)\frac{f(x_0)+f(x_k)}{2}.
$$

To use this expression as a lower bound on a credit, prove the pointwise lower envelope and nonnegative segment widths first. Subtracting the credit then gives an upper bound on cost. An affine candidate lies below the minimum of several affine functions on a segment if it lies below each one at both ends. A proved slope order can sometimes reduce the test to one end.

Retain breakpoints used to make actual decisions. At clipping, saturation, denominator changes, new active pieces or reversals, prove the envelope survives or split the segment. Endpoint checks alone cannot exclude a lower interior value. Check which comparisons allow equality and which require at least one strict inequality.

### Discrete envelopes for rounded tables

Suppose the desired claim is $D_i(j)\le H c(ki+j)$ for integer $0\le j\le k$, where $H\ge0$ and $D_i$ is affine in $j$. One sufficient certificate uses a positive integer $m$ and an integer-valued function $Q$ satisfying

$$
Q(t)\le m c(t),\qquad Q(t)+Q(t+2)\le 2Q(t+1)
$$

on each required point and triple. Then $H Q(ki+j)-mD_i(j)$ is discretely concave. Its consecutive differences are nonincreasing, so its minimum on a finite interval is at an endpoint. Prove this lemma, including lengths zero and one, and verify both endpoint margins are nonnegative. The lower-envelope relation and $m>0$ give the target inequality. Reverse the directions and curvature appropriately for an upper envelope.

Rounding and caps can destroy concavity. Deal with remainders, complements, saturation and changing denominators explicitly. A polynomial comparison after clearing positive denominators can prove the envelope direction. Curvature still needs a proof about the function actually controlling the interior. Splitting into pieces requires coverage of the seams and any neighboring points needed by the differences.

For polynomials on nonnegative inputs, coefficientwise domination is a sufficient test. On $0\le x\le H$, another sufficient certificate is a polynomial $R$ with nonnegative coefficients such that $A+HR$ is coefficientwise at most $B+XR$, where $X$ is the indeterminate. Evaluate at $x$ and use $xR(x)\le HR(x)$ to obtain $A(x)\le B(x)$. Failure of this test is inconclusive. Consider a shift, subdivision, degree increase, different scale or exact verification.

### Thresholds and state chains

A monotone threshold can cover a column of a grid only where its hypotheses hold. Keep the original branch outside that region. Checking a shared vertex once requires proving that the coordinates, state and branch agree at each seam. Treat switch points separately. Count the validation of threshold tables, shared vertices, address pages and invariants as part of the method.

## 6. Rebuild and review

1. **Bind the sources.** Use a fresh authorized workspace and the exact toolchain. Verify a complete ordered manifest before and after checking. Keep the source, generated data, root entry point and compiled artifacts distinct. Confirm every source file contributing to the result is represented.
2. **Separate the layers.** Keep the original task, decoder, arithmetic lemmas, soundness, concrete data and final application identifiable. Restrict data modules to required imports. Check that aggregation exports the promised type and accounts for every block.
3. **Check the roots.** Review each statement and its semantic definitions independently of the checker. Compare each root's transitive axioms and inspect the owned modules. If two versions differ structurally, provide a proved implication or equivalence and retain an outer theorem of the original type.
4. **Exercise a consumer.** Import the built result from another module and use its public theorem to derive a consequence in the original vocabulary. Independently rebuild the frozen sources and required dependencies for any claim of independent reproduction.
5. **Record the level of evidence.** Compiling a local module, replaying compiled declarations, a fresh source build, another kernel implementation and independent human understanding are distinct checks. Describe each one you actually completed. A timeout, exhausted memory, parser failure, missing output or pending task is not a pass.

When reusing imports, compare the ordered import descriptions, visibility, options, plugins, exact compiler and all actual dependencies. Check siblings against their intended unextended environment. A matching declaration name in a warm cache is insufficient. If exporting for another checker, record exporter and checker revisions, data digest, mode, status and positive output. Read back statements and certificates when needed. Two checkers reading one export still share the exporter.

Run only trusted material in a trusted environment. Lean code, elaborators, plugins and build scripts can execute code. Use a separate restricted review environment for untrusted submissions. Respect the project's resource locks, worker limits and existing sessions. Independent workers need read-only dependencies, isolated output directories and explicit resource budgets. Keep failed attempts and a rollback path.

## 7. Evaluate engineering changes on equal terms

Only claim a speedup for the measured workload. Freeze the same named targets, inputs, index set, precision and trust basis. Compare the original route, shared scalar representation and applicable block method. Try a small block, different sizes, distinct branch patterns and the slowest block. If the input arrives packed, use that same input for the scalar comparison. Report isolated arithmetic or synthetic input separately.

| Measurement | Keep separate |
| --- | --- |
| Preparation | Search, witness generation, conversion, source rendering, disk writes, reused inputs |
| Execution | Queue and lock wait, parallelism, elapsed time, user and system CPU, peak memory and measurement scope |
| Verification | Imports, data declarations, elaboration, type checking, kernel replay, axiom checks and semantic bridges |
| Size | Module and declaration counts, source and certificate bytes, proof-node convention, all compiled module parts |
| Repetition | Fresh source build, warm dependencies with target rebuilt, complete cache hit, one-block edit and downstream rebuild |

Distinguish one-time library costs from the checks required for each delivery. Alternate execution order, retain raw paired timings, dispersion, outliers and failures. Do not add nested profiler times or independent process memory peaks. Restarting a process does not clear the operating system's page cache. Include cache validation, export, reload, invalidation and the cost of rebuilding dependent blocks.

For a one-time cost $C$ and old and new per-batch costs $A$ and $B$, the simple break-even condition is $A>B$ and $N(A-B)>C$. Test it against observed end-to-end cost and memory limits. A faster inner operation might lose to larger imports or expanded proof terms. Compare separate shards with their parent, partial grouping and full grouping. Keep stable root names and downstream checks. Prefer smaller blocks to silently increasing global limits.

## 8. Decide what can be claimed

A batch is ready for review only when the original targets, source identities, complete coverage, accepted data, soundness argument, bridge to the goal, actual trust dependencies and required replay evidence all agree. Record any unmet obligation by name. Limit a partial result to the exact checked domain. Record the decision, reviewer and version separately from generated evidence.

For example, a valid allocation can witness feasibility without proving optimality. Checking one grid row cannot supply an absent argument for continuity. A lower runtime for certificate checking does not establish a better complexity bound for the algorithm being certified.

The packaged example demonstrates a small instance, a general soundness theorem, an imported consumer and a scoped axiom audit. Treat it as an illustration. It cannot give a project its independent review, a performance claim or permission to publish.
