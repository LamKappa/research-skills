---
name: research-route-review
description: "Review a proof strategy or algorithmic research direction. Locate the first unsupported inference, compare competing ideas and identify a test that could change the next step. Use when evaluating arguments, counterexamples and research handoffs."
license: MIT OR Apache-2.0
---
# Review a research direction

State whether the original claim is established, refuted or open. Locate the first step whose justification would change what to do next. Use the researcher's language for the explanation. Keep the original notation and scope of each claim. For a short discussion, give the argument or counterexample directly. Checkpoints are useful when a decision must survive several rounds of work.

## Compare strategies

- **Fix the problem.** Spell out the input, quantifiers, information available at each decision, tie handling, resource limits and required output. For an independent attempt, use only the materials authorized for that phase.
- **Locate the gap.** Trace the claim back to the first unsupported inference. If several choices each have a witness, check whether a single witness works for all of them. If the algorithm selects the best of several candidates, compare them on the same input and compatible outcomes.
- **Identify the gain.** List the hypotheses each strategy still needs. Retain the gap identifier when a renamed approach depends on the same inference. For a new condition, say which original inputs it now covers and which remain. Keep a local counterexample, a failed candidate and a refutation of the whole claim separate.
- **Choose a test.** Prefer the least costly check that could change the decision. Explain where a positive result would fit and which statement a negative result would eliminate. Run the check when the available evidence permits.

For a possible transfer, describe who knows what and when, which decisions interact and how failure is observed. Match that structure against the original source. If only the vocabulary overlaps, describe the analogy and the missing step. Respect the scope of the requested search.

## Recommend the next step

Name the claim that survives a failed attempt. When two consecutive rounds leave the same gap and the proposal repeats an earlier experiment, identify what the repetition can distinguish or give a concrete condition for reopening the approach.

For a durable handoff, use the [checkpoint format](references/checkpoints.md). The [read-only checker](scripts/check_route.py) scans the specified directory for related Markdown histories and opens cited evidence. Choose a directory authorized for that purpose. When the user supplied isolated passages, review those passages directly.

## Try the example

Use Python 3.11 or later and the standard library. The checker needs no project history, external service or other skill. Run these commands from the skill directory and compare the [three checkpoints](examples/handoff.md) against the [argument](examples/evidence.md).

```sh
python3 -B scripts/check_route.py --project-root examples --plan 'handoff.md#sets'
python3 -B scripts/check_route.py --project-root examples --plan 'handoff.md#intervals'
```

The first report retires a false general rule. The second recovers a construction for closed intervals. The checker validates records and citations. Read the actual proof before accepting the implication.
