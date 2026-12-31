# A complete certificate for packing boxes

**Problem.** Four destinations need 0, 4, 3 and 7 units. Each box holds three units. A box may serve only one destination. Can a plan meet every demand within six boxes, and can it be proved optimal?

**Witness.** Send 0, 2, 1 and 3 boxes. The certificate is just this proposed list. The input and the theorem do not depend on how the proposal was found.

| Destination | Units | Boxes | Capacity | Unused capacity |
| --- | ---: | ---: | ---: | ---: |
| 0 | 0 | 0 | 0 | 0 |
| 1 | 4 | 2 | 6 | 2 |
| 2 | 3 | 1 | 3 | 0 |
| 3 | 7 | 3 | 9 | 2 |

With demand $d$ and a proposal of $a$ boxes, test $d\le 3a<d+3$. The left inequality ensures coverage. For any other feasible count $b$, we have $3a<d+3\le 3b+3$. Since both counts are integers, $a\le b$. Adding these inequalities over the original rows proves optimality. The proposed total is $0+2+1+3=6$.

## Run it

The example needs Python 3.11 or newer on macOS or Linux and an installed Lean 4 SDK. No external Lean packages are needed. Review the bundled sources before running them.

From the skill directory, use the following commands if `lean` already selects the trusted compiler you want. The first two lines find the SDK binary behind a toolchain manager. To use a project-specific compiler, run those lines in that project first, then return to the skill directory. You can also set `LEAN` directly to the physical absolute path of the SDK's `bin/lean`.

```sh
SDK="$(lean --print-prefix)" || exit 1
LEAN="$(python3 -IB -c 'from pathlib import Path; import sys; print((Path(sys.argv[1]) / "bin/lean").resolve(strict=True))' "$SDK")" || exit 1
WORK="$(mktemp -d "${TMPDIR:-/tmp}/packing.XXXXXXXX")" || exit 1
python3 -IB scripts/run_example.py --lean "$LEAN" --out "$WORK/packing"
```

Expect `example_checked` with four audited modules and five named theorems. Inspect `"$WORK/packing/Review.log"` for the individual axiom lists.

For an additional fresh kernel replay choose a new directory and add `--replay`. This uses the selected SDK's sibling `leanchecker` and asks it to replay `Consumer` and its dependencies from a fresh environment. It can take substantially longer than compiling these small files.

```sh
python3 -IB scripts/run_example.py --lean "$LEAN" --out "$WORK/replay" --replay
```

The runner creates the named output directory, derives the example's compiler binding, copies the bundled policy and fixed source files, then compiles the modules and checks the report. It never updates the caller's project. A temporary directory is not a sandbox. Inspect the log for a failed step and use a new output directory on another run.

## Trace the proof

1. [Task.lean](Task.lean) states the original problem in terms of indexed demands, a list of matching length and a budget. The default value for a missing index is irrelevant because the theorem requires equal lengths and only uses indices in the input domain.
2. [Checker.lean](Checker.lean) checks both lists in lockstep. `covers_cons` relates the recursive view to the original indexed predicate. `row_min` proves the arithmetic step. `rows_sound` combines it by induction, retaining one feasible plan and comparing its sum with every feasible alternative. `sound` adds the budget test and returns the original goal.
3. [Instance.lean](Instance.lean) uses `decide +kernel` on closed data. `Shipping.certified` applies the general theorem. The file also checks the empty instance and rejects missing, extra, swapped, insufficient, wasteful and over-budget data.
4. [Consumer.lean](Consumer.lean) imports the instance and recovers the four indexed inequalities and budget guarantee without calling the checker again.
5. [Review.lean](Review.lean) reports each root and audits the imported declarations. [scope.json](scope.json) declares the expected modules and roots independently of the report. Compare them with [the audit procedure](../../references/audit.md).

## Inspect or reproduce a run

Read `rules.json` for the policy, `audit.json` for observed dependencies of each theorem, and `run.json` for source and output digests, command arguments, elapsed times and return codes. The individual logs preserve the original outputs. A complete run ends with `example_checked`. No independent reviewer or performance comparison is implied.

The exact axiom sets and counts can differ across compilers. In a test on Lean 4.35.0 and 4.37.0, the same equality proof used an additional allowed axiom on the latter build. The policy ceiling stayed fixed. This is why the report lists the dependencies of each theorem separately.

To change the example, work on a separate copy. Try dropping the last count or replacing it by 2. The original statement still demands all four rows. A proof by decision of acceptance for that altered proposal should fail. Conversely, removing a root from the review while keeping the independent scope should fail the report check.
