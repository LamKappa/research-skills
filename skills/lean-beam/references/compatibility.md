# Working without a built-in guide

<!-- Modified for Research Skills from Lean Beam guidance at 375b6077d6ee2ddfdfbf0d129230bbb5bfc3daef. -->

Resolve any `check_needed` result first. The two builds below both report Beam 0.2.0. The accepted diagnostic options differ. For other installations use the actual CLI help or MCP declarations returned by that installation.

| Tested build | Extra CLI arguments for full diagnostics | Extra MCP input fields |
| --- | --- | --- |
| [Beam in Lean 4.35.0](https://github.com/leanprover/lean-beam/tree/8bcac69d31e4738542a8278af524a816b99b5400) | `+all-diagnostics` | `{"diagnostics_in_result":true,"diagnostic_scope":"all"}` |
| [Beam in Lean 4.37.0](https://github.com/leanprover/lean-beam/tree/af3ebb9e7a45ce788762ce1739c5bd0ec165c647) | `--diagnostics all` | `{"diagnostics":"all"}` |

## CLI trial

Place the [example file](../examples/Probe.lean) in a disposable Lean project using the selected SDK. Set `BEAM` to the absolute executable path. If you are authorized to start a new owner and none exists, run `"$BEAM" serve` from the project root and leave that process running. From a second terminal in the same project, sync the file.

```sh
"$BEAM" sync Probe.lean
```

For full diagnostics, append the elements of `sync_args` in order after the filename. Set `VERSION` from the returned `result.version`. The line and UTF-16 character offsets are zero-based. The tactic in this example starts two spaces into the second line.

```sh
"$BEAM" run-at Probe.lean "$VERSION" 1 2 'rfl'
"$BEAM" run-at Probe.lean "$VERSION" 1 2 'exact Nat.zero'
```

The first tactic should succeed and the second should fail. Both requests can return successfully. Inspect `result.success`, remaining goals and diagnostics. Probes leave the source file unchanged. After editing, sync again and check `result.readiness.save_ready` and `result.diagnostics.counts`. Save readiness can coexist with a placeholder proof.

When you are finished with your own owner and authorized to close it, stop it through the same installation. Confirm `status` reports `absent` before moving on to a project build.

## MCP trial

Use only advertised tools. Pass a `workspace` object containing the absolute project `root`. Set the `lean_sync` path to `Probe.lean`. Add the returned `sync_fields` as individual input fields for full diagnostics. Use the fresh version for `lean_run_at` with `line=1`, `character=2` and the strategy in `text`. Inspect the structured output and error fields. When done with a workspace you created, use `lean_drop_workspace` and check `dropped`.
