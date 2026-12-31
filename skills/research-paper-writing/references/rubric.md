# Reading and scoring an algorithms manuscript

The [rubric](../assets/panel.json) gives 27 tests worth 100 points. These anchors explain how to use them on a reading copy. Start with the author's actual claim, the intended reader, the version and the material you were allowed to inspect. Record a concrete location, reason and edit for each judgment. See the [worked reading](../examples/intervals-review.json) and [commands](panel.md) for one paper or a comparison.

## Calibrate the scale

Use integers from 0 to 4. **0** means a required element is absent or contradicted. **1** means the intent is visible but an essential condition is missing. **2** means the relevant argument is identifiable but a substantial step has to be reconstructed. **3** means the reader can check it with a local repair or clarification. **4** means the reader can perform the stated test from the supplied evidence. A short direct proof can earn full credit.

Use `null` with a specific reason for material genuinely unavailable to the reviewer or an inapplicable question. A missing proof that the manuscript owes the reader earns a low score. For a different genre, agree on a suitable rubric before reading. Never invent algorithmic costs, a prior draft or a comparison paper to fill a form.

## What to test

The middle column illustrates a 2. The final column describes observable evidence for a 4. Judge intermediate scores by the size of the missing argument. Each row uses the identifier and weight in the JSON. A star marks a required item for calculating a total.

### A · Audience and contribution · 15

| ID | Weight | 2 · Needs reconstruction | 4 · Reader can check |
| --- | ---: | --- | --- |
| A01 | 3 | The abstract gives a result without a usable benchmark or mechanism. | Restate the task, benchmark, guarantee and one concrete move from the abstract alone. |
| A02 | 3 | An application is named but its obstacle is implicit. | Explain why the previous guarantee or construction leaves a meaningful difficulty. |
| A03 | 4 | A technique is named without showing where the proof needs it. | Remove the new step and identify the precise inference that fails. |
| A04 | 3 | The text reports an improvement without specifying which premise or proof changed. | Compare against the named earlier version and locate exactly what survives and what changes. |
| A05 | 2 | Adjacent results are listed without reconciling models. | Match inputs, outputs, information, costs and valid parameter ranges before comparing. |

### B · Specification and evidence · 16

| ID | Weight | 2 · Needs reconstruction | 4 · Reader can check |
| --- | ---: | --- | --- |
| B01 | 4 | Examples suggest the domain but leave an endpoint or feasibility rule implicit. | Construct a legal input and an illegal one, including representation, objective and exceptions. |
| B02 ★ | 5 | The reader has to infer whether two guarantees hold on one outcome. | Write the quantifiers in order, including all shared witnesses, choices and probability events. |
| B03 | 4 | A reference identifies a source but the substitution is unclear. | Locate the cited statement in that version and check each hypothesis under the actual substitution. |
| B04 | 3 | A reused symbol needs a long search for its type or owner. | Recover the object's type, unit, scope and decision maker at its most distant use. |

### C · Construction and implementation · 17

| ID | Weight | 2 · Needs reconstruction | 4 · Reader can check |
| --- | ---: | --- | --- |
| C01 | 5 | The main branch works but a tie, cutoff or stopping rule must be invented. | Execute a complete branch, including enumeration order, ties, termination and output. |
| C02 | 4 | It is unclear when a required quantity becomes available. | Trace every decision using only the information available at that time. |
| C03 ★ | 4 | A value is obtained but part of the witness must be reverse engineered. | Decode a feasible answer in the original identifiers, with multiplicities and recovery cost. |
| C04 ★ | 4 | The main loop is costed but preparation, precision or output needs reconstruction. | Recompute time and peak storage including all passes, numeric width, queries and output. |

### D · Mathematical argument · 32

| ID | Weight | 2 · Needs reconstruction | 4 · Reader can check |
| --- | ---: | --- | --- |
| D01 | 4 | Lemmas are findable but their dependency order must be inferred. | Trace the final conclusion backward to its lemmas and reconstruct it in dependency order. |
| D02 | 4 | One application silently changes a parameter or input. | Instantiate the most distant call, checking every premise and the direction of implication. |
| D03 ★ | 6 | The decisive step is plausible but one direction needs a new argument. | Rederive the decisive line without a new assumption, circularity or restriction of the domain. |
| D04 | 5 | Local bounds are plausible but overlaps or multiplicities need reconstruction. | Account for every contribution exactly as many times as required by the global bound. |
| D05 ★ | 5 | A bound ends in an auxiliary objective with a missing substitution. | Follow every inequality back to the original promise, checking its direction and constants. |
| D06 | 4 | Typical inputs work, but an endpoint or degeneracy is left to the reader. | Check empty and singleton cases, equality, ties, extremal parameters and exceptional branches as applicable. |
| D07 | 4 | An invariant is stated without a full update or error argument. | Verify initialization, preservation, termination and any limiting or accumulated error steps. |

### E · Verification path · 9

| ID | Weight | 2 · Needs reconstruction | 4 · Reader can check |
| --- | ---: | --- | --- |
| E01 | 4 | A numerical example works but the route to complete coverage is obscure. | Reproduce one tight constraint exactly and locate the argument covering the full domain. |
| E02 | 3 | A supporting artifact is mentioned but its role is unclear. | Separate what the text proves from the exact dependencies on external work, code or formal evidence. |
| E03 | 2 | One direction of a long reference is hard to follow. | Go from claim to distant support and back to the correct claim and version. |

### F · Writing and presentation · 11

| ID | Weight | 2 · Needs reconstruction | 4 · Reader can check |
| --- | ---: | --- | --- |
| F01 | 3 | A paragraph forces the reader to backtrack across unexplained names. | Trace the subject, operation and consequence through the transition on a first reading. |
| F02 | 2 | A diagram or equivalent passage leaves a key relation implicit. | Reconstruct the key operation, boundary convention, orientation and failure case from the figure or prose. |
| F03 | 3 | A page break or equation layout detaches a condition from its claim. | Read the rendered copy at its intended size with conditions, labels and equation scope intact. |
| F04 | 3 | An ambiguous reference changes what a careful reader has to infer. | Identify the subject, scope, qualification and referent of every consequential sentence. |

## A calibration example

For D03, consider a recurrence that includes or omits the last job. A 0 contradicts a feasible schedule or omits the justification. A 1 recognizes the split but never identifies the compatible jobs. A 2 proves that deleting the last job leaves a prefix solution but omits the converse. A 3 proves both directions but leaves a local index convention unclear. A 4 proves both directions, including endpoint equality and the empty prefix, under the stated ordering.

## Interpret the result

Compute `25 × sum(weight × score) / sum(weight)` using only items scored on every reading. The default minimum common weight is 90. B02, C03, C04, D03 and D05 must each be scored. A score of zero is an observed judgment and still counts toward coverage. If coverage fails, withhold the total. An individual objection can require revision even with a high score.

For paired results use the [panel rules](panel.md) for balance, disagreement, margins and version checks. Numbers summarize the supplied judgments. Read the objection and the original proof before resolving any dispute.
