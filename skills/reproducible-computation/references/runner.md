# Block runner

Use Python 3.11 or newer on macOS or Linux. Review both programs before execution. They run with the user's system permissions. A temporary directory, reduced environment and isolated Python interpreter do not prevent untrusted code from using the network or other files.

## Program contract

Each block runs a trusted single-file Python program in a separate process. It reads one JSON object from standard input and prints one JSON value to standard output. Use the standard library only. Avoid background tasks and external writes. Include random seeds and other necessary parameters in the input so a block can be reproduced from its bounds.

```json
{"start": 1, "stop": 301, "input": {"factor": 1}}
```

Integer ranges include `start` and exclude `stop`. The last block may be shorter than `--size`. Choose a reduction with `--combine`.

- `sum-int` accepts JSON integers. It rejects booleans and floats.
- `sum-rational` adds strings such as `"7/12"` and `"-5"` as exact fractions. Denominators must be positive.
- `collect` keeps the JSON values in range order. Represent decimals as strings when the digits must be exact.

An optional `--checker` is a second trusted Python file. It receives the whole range, original input and an extra `result` field. It must print the JSON boolean `true`. Prefer a genuinely different derivation. A successful check cannot establish that the two methods are independent.

## Stop and resume

`run` creates a new output directory. `--limit N` processes at most N new blocks. `--timeout` sets a per-process limit in seconds, 120 by default. Completed blocks remain available after errors or timeouts.

When resuming, explicitly supply `--resume` with the original program, input, range, block size, reduction and optional checker. A change to the program, input, runtime or plan requires a new output location. Preserve old records when investigating a mismatch.

`plan.json` identifies the range, reduction, programs, input, interpreter and runner. Each `block-*.json` stores its index, bounds and value. The final summary checks the order, gaps, digests and last endpoint. The runner writes `result.json` only after every block completes and any supplied checker passes. An orphaned `.saving-` file does not count toward coverage.

`verify --out DIR` reconstructs the summary from stored results. Optionally pass a previous `--plan` digest. The `check` field reflects the recorded checker outcome. Keep the original input, software and environment to repeat the computation. Digests cannot authenticate the publisher.

## Check before a restart

Set `WORK` to the parent directory you retained and `PLAN` to the digest printed by the first run. From the skill directory, inspect the saved blocks without starting the program.

```sh
python3 -IB scripts/compute.py verify --out "$WORK/squares" --plan "$PLAN" || [ "$?" -eq 3 ]
```

In the [example](../SKILL.md), two completed blocks cover [1,301) and [301,601). The next two cover [601,901) and [901,1001). The final block is shorter. A changed interpreter can still inspect the stored record, but resuming execution requires the original runtime identity. Preserve the earlier files if you need to start a new plan.

## Limits and exit status

Exit code 0 means a final summary exists. Code 3 indicates partial work. Code 2 indicates an input, execution or verification error. Source files, the input and individual block results are limited to 2 MiB each. Combined block values are limited to 64 MiB, with at most 10,000 nonempty blocks. For results above 4 KiB the report points to `result.json`. Keep actual results in an approved location.
