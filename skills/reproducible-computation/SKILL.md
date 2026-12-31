---
name: reproducible-computation
description: "Run, verify and resume mathematical or scientific computations. Choose exact or numerical methods, preserve input and code identity, check completed intervals and produce a reproducible result."
license: MIT OR Apache-2.0
---
# Reproducible computation

Return the value, object or experimental conclusion the user requested. Explain the conditions under which the result is reliable in the user's preferred language. Keep units and significant digits consistent with the request. For long runs or a reproducible handoff, keep the inputs, program, environment and validation procedure together.

## Choose a method

1. Specify the domain, endpoints, output type, units and tolerance. Look for structure that simplifies the calculation. Estimate time, memory and output size. When costs vary, sample representative inputs.
2. For exact work use integers, rationals or appropriate symbolic tools. For numerical work choose precision according to the error sources. Check residuals, increase precision or compare a second method. Rigorous bounds need justified error control. See [method selection](references/methods.md).
3. Use the project's existing environment. Confirm that a requested backend can actually perform the computation. If a fallback is needed, explain what it can establish and which part of the original request remains outstanding. Use only authorized tools and inputs.
4. Distinguish a successful process, a complete artifact, agreement with a separate calculation and a proof of a general result. Report what was actually checked.

## Resume a partitioned computation

For independent integer ranges and a trusted single-file Python program, see the [block runner](scripts/compute.py) and its [input format](references/runner.md). For a multi-file program, specialized software or accelerator experiment, keep the existing project entry point. Check the same ingredients, including version identity, coverage and the verification method.

Use Python 3.11 or later with the standard library and POSIX file locking on macOS or Linux. The example needs no external solver, account, accelerator or cluster. Run it from this directory. The first call deliberately stops after two blocks with exit code 3. The shell checks for that status so the example also works with `set -e`.

```sh
WORK="$(mktemp -d "${TMPDIR:-/tmp}/blocks.XXXXXXXX")" || exit 1
printf '%s\n' "$WORK"
python3 -B scripts/compute.py run --program examples/squares.py --checker examples/check_squares.py \
  --input examples/input.json --out "$WORK/squares" --start 1 --stop 1001 --size 300 --combine sum-int --limit 2 || [ "$?" -eq 3 ]
```

Expect `partial` with `next_start` equal to 601. Save the printed directory and the `plan` digest before leaving this shell. For work you need to retain, set `WORK` to a persistent private directory before the first run. In a fresh shell, return to the same skill directory and set `WORK` to the directory you saved. Keep the same interpreter and files. Do not create a new temporary directory when resuming.

```sh
python3 -B scripts/compute.py run --program examples/squares.py --checker examples/check_squares.py \
  --input examples/input.json --out "$WORK/squares" --start 1 --stop 1001 --size 300 --combine sum-int --resume
python3 -B scripts/compute.py verify --out "$WORK/squares"
```

For the [sample input](examples/input.json), [direct summation](examples/squares.py) and the [closed form](examples/check_squares.py) agree at 333833500. `verify` checks stored blocks and reconstructs the summary without running the program. Use a fresh directory or an independent method to test the computation itself again.
