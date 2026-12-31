# Checkpoint format

Record the mathematical conclusion and the open cases in ordinary Markdown. Add a fenced JSON block labeled `route-checkpoint` as in the [worked example](../examples/handoff.md). Use UTF-8, unique keys and paths relative to the chosen project root. Start a fresh history for real work.

| Field | Meaning |
| --- | --- |
| `id`, `route`, `candidate` | An identifier unique in the file, a research direction and the particular version being tested |
| `previous` | `null` initially, then the actual predecessor such as `handoff.md#baseline` |
| `gap_id`, `gap` | A stable identifier and the inference that needs justification |
| `effect` | `unchanged`, `narrowed`, `closed` or `refuted` |
| `evidence` | A list of entries with `kind`, `scope` and `source`. Use an empty list when there is no evidence |
| `next` | A `kind` and an `action`. For `test` give distinct `if_holds` and `if_fails` decisions. Use `repeat` or `stop` where appropriate |
| `review` | `null` or a citation to the review record. The checker cannot verify a reviewer's independence |

A source such as `{"file":"evidence.md","line":7,"end_line":9}` uses one-based inclusive lines. For a single line omit `end_line`. Cite ordinary text files within the authorized scope.

## Start your own history

Choose a dedicated folder containing only material you may inspect. Set `PROJECT` to that folder and `CHECK` to the absolute path of [check_route.py](../scripts/check_route.py). In a new `notes.md` file, write the original claim and one block like the one below. Change the example text and identifier to match your actual question.

````md
```route-checkpoint
{
  "id": "first",
  "route": "Sort jobs by finish time",
  "candidate": "Keep the last selected finish",
  "previous": null,
  "gap_id": "touching",
  "gap": "May a new job start exactly when another ends?",
  "effect": "unchanged",
  "evidence": [],
  "next": {
    "kind": "test",
    "action": "Check two jobs that share only a boundary in the stated input model.",
    "if_holds": "Permit equality and check the greedy exchange.",
    "if_fails": "Use strict separation and recheck the example."
  },
  "review": null
}
```
````

```sh
python3 -IB "$CHECK" --project-root "$PROJECT" 'notes.md#first'
```

Inspect the decision. Append a second checkpoint only after performing the test. Use `"previous": "notes.md#first"`, preserve `gap_id` for the same inference and cite the original evidence. A finite example alone is `regression`, even if it suggests the right convention. Use `gap_proof` for a general argument. A new check does not schedule work.

## What each kind of evidence can establish

- `regression` describes a finite check. `conditional` needs a further assumption. `local_refutation` eliminates a local claim. `candidate_refutation` eliminates a specified version.
- `gap_proof` supports narrowing or closing a gap. Use `gap_refutation` for a failed inference and `mechanism_refutation` for a failed mechanism.
- `target_proof` and `target_refutation` address the full target. Check the complete quantifiers against the cited source.
- To claim increased coverage, supply `coverage.before`, `added`, `remaining` and `derivation`, with the last pointing to the new argument. Reusing old passages alone cannot demonstrate an improvement.

## Continuing the work

When two rounds leave the same gap, use `next.difference` to explain what the next experiment could distinguish. When retiring a strategy, set `next.restart_if`. A later restart needs `restart.reason` and a fresh `restart.source`. Add `restart.condition` when an earlier record omitted the trigger.

For an independent branch, provide `fork.old_premise` and `fork.new_mechanism` with a discriminating test. When borrowing a method, give the original source, correspondence and limitation in `transfer.source`, `transfer.mapping` and `transfer.limit`.

## Reading a report

Use `--project-root` to select an authorized directory. The checker follows the predecessor chain and looks for related checkpoints in other visible Markdown files. It skips hidden folders, installed skill trees and symlinks during discovery. Work on unrelated investigations in separate directories.

The default report is JSON. `--brief` omits empty fields. Use `--plan` for a human-readable recommendation. An exit code of zero means the checkpoint could be read. Inspect `action` for `continue`, `review`, `redirect` or `stop`. The tool neither modifies the project nor starts tasks.

Since v0.2.0 the JSON field names and generated descriptions are in English. Pass `--legacy-keys` with full or compact JSON if an existing reader expects v0.1.0 field names. User-authored statements and the input checkpoint format are unchanged.
