# Score one manuscript or compare multiple drafts

Choose [15 proof-centered criteria](../assets/panel-math.json) or [27 algorithm criteria and scoring anchors](rubric.md) according to the claims. A proof-only paper should not be penalized for lacking executable code, experiments, an earlier draft or a long appendix. A reviewer supplies the judgments. The [read-only helper](../scripts/panel.py) checks the supplied files and computes exact scores. It cannot read a proof for you, verify reviewer independence or resolve objections.

Run these examples from the extracted skill folder using Python 3.11 or later. All inputs are included. No TeX, account or network connection is needed. The filled forms illustrate the arithmetic and how to justify a score. They are synthetic exercises, with no independent review claimed.

## Try one paper

Inspect the [manuscript](../examples/intervals.tex) and the [filled example](../examples/intervals-review.json). Each item gives a location, reason and edit. Run the following command.

```sh
python3 -IB scripts/panel.py --single --standard --root examples \
  --paper A=intervals.tex --vote intervals-review.json
```

Expect `common_weight` of 90 and `totals.score` of 835/9, displayed as **92.78**. The weighted sum of the raw scores is 334. Multiply it by 25 and divide by 90. No prior draft, external slides or rendered copy was supplied for this source-only exercise, so A04, B03 and F03 are unscored. The question about row numbers remains open. Check `adjudication_required` even when a score is available.

For your own paper set `P` to the physical directory containing the reading copy, and replace `draft.tex` with its actual relative filename. A PDF or other UTF-8 text also works. Use `pwd -P` from the directory if a shell alias or link obscures the physical path. The helper reads only the named inputs and prints JSON. Save the blank output to a **new** file such as `review.json` in that directory. In a POSIX shell this subshell refuses to overwrite a regular file.

```sh
( set -C
  python3 -IB scripts/panel.py --single --standard --root "$P" \
    --paper A=draft.tex --template reader1 > "$P/review.json"
)
```

Open the form in a text editor. Fill the fields described below and keep the mode, IDs, order and hashes unchanged. For a self-review say so in `coverage`. Recompute with the same rubric and manuscript.

```sh
python3 -IB scripts/panel.py --single --standard --root "$P" \
  --paper A=draft.tex --vote review.json
```

`--single` uses one reader and one paper. It preserves the selected rubric's item weights, required items and minimum coverage. It produces no ranking, paired differences or claim of consensus. A single ballot cannot stand in for a missing panel. If the manuscript changes, keep the old form and issue a new one.

## Try a paired comparison

Read [excerpt A](../examples/pair/A.md) and [excerpt B](../examples/pair/B.md). For this small exercise the [three-item rubric](../examples/pair/rubric.json) uses two readers in opposite orders. Examine their [first ballot](../examples/pair/r1.json) and [second ballot](../examples/pair/r2.json).

```sh
python3 -IB scripts/panel.py --root examples/pair --rubric rubric.json \
  --paper A=A.md --paper B=B.md --vote r1.json --vote r2.json
```

The means are **22.92** for A and **91.67** for B. For example, the first reader gives A the raw scores 1, 0 and 2 with weights 2, 3 and 1. Its score is `25 × (2 + 0 + 2) / 6 = 50/3`. The pairwise mean difference A minus B is −68.75. Both readers flag the same counterexample to A. B assumes a narrower family of sets. Its higher score cannot prove the unrestricted claim. See [how to compare the actual claims](comparison.md).

## The mathematical proof profile

The optional rubric has five groups (problem and contribution, statements and notation, argument, verification, exposition), 15 items, total weight 100 and an intersection of rated items of weight at least 90. Required items are S01, S02 and P02–P05. By default use two papers and four readers, two in each order. The test in each item states the action corresponding to score 4; its anchor_2 states a specific partial state. Adapt the settings before reading, not after inspecting the scores.

~~~sh
# From the extracted skill directory, issue a blank single-review ballot:
python3 -IB scripts/panel.py --single --math-standard --root examples \
  --paper A=midpoint.tex --template reader1
~~~

For a pair use `--math-standard` with two paper bindings and `--order A B` or `--order B A` when issuing a ballot. Then recompute after all four complete bound ballots are available. To customize or pin the rubric copy `assets/panel-math.json` into the authorized input directory and choose it using `--rubric`. Never choose both standard flags. Do not directly compare numerical totals produced by different criteria or weights. Score the intended paper type and actual claims, and distinguish a self-review from an independent panel.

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

Use `--standard` to read the exact bundled rubric without copying it. To customize or pin a rubric, put a reviewed copy of [panel.json](../assets/panel.json) into your input directory under a new name such as `rubric.json` and use `--rubric rubric.json` instead. Select exactly one source. If necessary, change `paper_count` (2–12), `reviewer_count` (1–64), the common weight and both vote thresholds together. The two vote thresholds must not exceed the number of readers. Single mode can use the same comparison rubric.

## Issue blank ballots for a panel

Run from the skill directory. Here `P` contains a reviewed `rubric.json` and three distinct reading copies. All input files must pass the [read-only input checks](checks.md). Use normalized relative names such as `A.pdf`, omitting any leading `./`. The helper prints JSON to standard output. Store a ballot only in a new, authorized file.

```sh
python3 -IB scripts/panel.py --root "$P" --rubric rubric.json \
  --paper A=A.pdf --paper B=B.pdf --paper C=C.pdf \
  --template r1 --order A B C
```

Use distinct reviewer IDs. Save each output separately, for example as `r1.json` through `r6.json`. With three drafts and six readers, one balanced option is ABC, BCA, CAB, ACB, CBA and BAC. Each reader records a judgment before accessing the next paper. The organizer checks the actual reading order and submission history.

- Preserve `reviewer`, `order`, `rubric_sha256` and `papers_sha256`. Supply each paper's `coverage` and `claim`. Set `status` to `complete` only after reading the agreed scope.
- Give every item a `score`, a specific `loc`, a reason in `why` and a proposed action in `edit`.
- An issue has a unique `key` within that paper, a rubric `item`, a `level`, a `scope`, a `loc` and an `argument`. Use X for a counterexample or contradiction, G for a missing premise or argument, Q for a clarification. Scope is `main`, `local` or `unclear`.
- Add `fusion` suggestions after the individual judgments are fixed. Unresolved `corrections` block scoring. Preserve old votes, adjudicate changes and freeze a new input set.

## Recompute and interpret a panel

```sh
python3 -IB scripts/panel.py --root "$P" --rubric rubric.json \
  --paper A=A.pdf --paper B=B.pdf --paper C=C.pdf \
  --vote r1.json --vote r2.json --vote r3.json \
  --vote r4.json --vote r5.json --vote r6.json
```

Each new ballot must match the exact rubric and all reading copies. With `--rubric`, an optional `--pin pins.json` adds an independent input manifest. It contains just two objects. `files` maps the relative rubric and vote paths to SHA-256 values, and `papers` maps paper IDs to their exact file digests. Use lowercase hexadecimal.

For a historical set where every ballot lacks both digest fields, use `--legacy-unbound --pin pins.json` only after checking the original assignments and records. The report will show `checked_ballot_bindings` as false. A new manifest cannot authenticate the history of old reviews.

If any reader cannot evaluate an item on any draft, omit that item everywhere for the total. For each reader and paper the score is $25\sum_i w_i x_i/\sum_i w_i$ over the common items. Average across readers. Below the required common weight or with a missing required item, `totals` is null. Calculations use exact fractions. Display values use two decimal places with half-up rounding.

Exit 0 indicates a generated template or completed calculation. Exit 1 indicates insufficient common support. Exit 2 indicates invalid inputs. `highest` means the largest mean. `meets_margin_and_votes` requires both the prespecified mean advantage and enough strict wins against every alternative. Inspect `pairs` for within-reader differences, `positions` for reading order, `disputed_items` for spread and disagreement, and the original ballots for the reasoning behind `issues`. A new revision needs a new review.

For the default six-reader rubric, the total must lead by at least 2 points with at least four strict wins against each other draft to meet both criteria. The corresponding item margin is 0.5 on the 0–4 scale. Check a score spread of at least 3 on any draft and any pairing where at least two readers favor each side. Inspect the actual locations behind the disagreement. A tie counts as neither a win nor a loss.
