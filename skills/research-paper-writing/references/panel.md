# Compare independent reviews on a common scale

Use a panel only when quantitative comparisons make sense. Read [the comparison workflow](comparison.md) first. The [panel helper](../scripts/panel.py) validates supplied ballots and computes paired summaries. It neither grades papers nor sends files, verifies independence or decides whether an objection is correct.

## Fix the rubric before reading

The [sample rubric](../assets/panel.json) contains 27 items in six groups with total weight 100. It is configured for three papers and six readers. Adapt the criteria and the `aggregation` settings together before distributing any material. The weights within each group must sum to the group's weight.

| Score | Reading anchor |
| --- | --- |
| 0 | The required argument is missing or contradicted |
| 1 | The intent is visible but a key condition is missing |
| 2 | The reader can locate the argument but must reconstruct an important step |
| 3 | The result can be checked with only a local difficulty |
| 4 | The reader can state the claim accurately and perform the requested check |

For instance, a 4 for executable steps requires tracing a concrete branch from the input through ties and output recovery. Use `null` with a reason when a reader cannot evaluate the item. A manuscript's own omission of required material is a reason for a lower score.

Assign anonymous IDs to the actual reading copies. The script binds one PDF or UTF-8 text file per ID. Keep a separate record of any attachments, redactions and transformations, plus the mapping back to originals.

## Issue blank ballots

Run from the skill directory. Here `P` contains a reviewed `rubric.json` and three distinct reading copies. All input files must pass the [read-only input checks](checks.md). Use normalized relative names such as `A.pdf`, omitting any leading `./`. The helper prints JSON to standard output. Store a ballot only in a new, authorized file.

```sh
python3 -IB scripts/panel.py --root "$P" --rubric rubric.json \
  --paper A=A.pdf --paper B=B.pdf --paper C=C.pdf \
  --template r1 --order A B C
```

Use distinct reviewer IDs. With three drafts and six readers, one balanced option is ABC, BCA, CAB, ACB, CBA and BAC. Each reader records a judgment before accessing the next paper. The organizer checks the actual reading order and submission history.

- Preserve `reviewer`, `order`, `rubric_sha256` and `papers_sha256`. Supply each paper's `coverage` and `claim`. Set `status` to `complete` only after reading the agreed scope.
- Give every item a `score`, a specific `loc`, a reason in `why` and a proposed action in `edit`.
- An issue has a unique `key` within that paper, a rubric `item`, a `level`, a `scope`, a `loc` and an `argument`. Use X for a counterexample or contradiction, G for a missing premise or argument, Q for a clarification. Scope is `main`, `local` or `unclear`.
- Add `fusion` suggestions after the individual judgments are fixed. Unresolved `corrections` block scoring. Preserve old votes, adjudicate changes and freeze a new input set.

## Recompute and interpret

```sh
python3 -IB scripts/panel.py --root "$P" --rubric rubric.json \
  --paper A=A.pdf --paper B=B.pdf --paper C=C.pdf \
  --vote r1.json --vote r2.json --vote r3.json \
  --vote r4.json --vote r5.json --vote r6.json
```

Each new ballot must match the exact rubric and all reading copies. An optional `--pin pins.json` adds an independent input manifest. It contains just two objects. `files` maps the relative rubric and vote paths to SHA-256 values, and `papers` maps paper IDs to their exact file digests. Use lowercase hexadecimal.

For a historical set where every ballot lacks both digest fields, use `--legacy-unbound --pin pins.json` only after checking the original assignments and records. The report will show `checked_ballot_bindings` as false. A new manifest cannot authenticate the history of old reviews.

If any reader cannot evaluate an item on any draft, omit that item everywhere for the total. For each reader and paper the score is $25\sum_i w_i x_i/\sum_i w_i$ over the common items. Average across readers. Below the required common weight or with a missing required item, `totals` is null. Calculations use exact fractions. Display values use two decimal places with half-up rounding.

Exit 0 indicates a generated template or completed calculation. Exit 1 indicates insufficient common support. Exit 2 indicates invalid inputs. `highest` means the largest mean. `meets_margin_and_votes` requires both the prespecified mean advantage and enough strict wins against every alternative. Inspect `pairs` for within-reader differences, `positions` for reading order, `disputed_items` for spread and disagreement, and the original ballots for the reasoning behind `issues`. A new revision needs a new review.
