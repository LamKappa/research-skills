# 没有内置指南时如何使用 Beam

<!-- Modified for Research Skills from Lean Beam guidance at 375b6077d6ee2ddfdfbf0d129230bbb5bfc3daef. -->

先看所选工具的检测结果。对于 `check_needed`，先解决项目、版本或接口冲突。下表是两个已实测的例子。其他安装由自己的帮助或工具声明决定可用参数。

| 测试组合 | CLI 同步文件时的附加参数 | MCP 同步文件时的附加字段 |
| --- | --- | --- |
| [Lean 4.35.0 的 Beam](https://github.com/leanprover/lean-beam/tree/8bcac69d31e4738542a8278af524a816b99b5400) | `+all-diagnostics` | `{"diagnostics_in_result":true,"diagnostic_scope":"all"}` |
| [Lean 4.37.0 的 Beam](https://github.com/leanprover/lean-beam/tree/af3ebb9e7a45ce788762ce1739c5bd0ec165c647) | `--diagnostics all` | `{"diagnostics":"all"}` |

## CLI 试一次

把[示例源文件](../examples/Probe.lean)放进自己的临时 Lean 工程。`BEAM` 为已选的绝对路径。仅当本工程确需新服务且没有现有持有者时，在工程根用 `"$BEAM" serve` 并保留该进程。在同一工程的另一个终端同步文件。

```sh
"$BEAM" sync Probe.lean
```

需要全部诊断时在文件名之后按原顺序传入 `sync_args` 数组里的参数。`VERSION` 从刚才的 `result.version` 读取。行和 UTF-16 字符从 0 开始计。示例在第二行缩进两格后试验。

```sh
"$BEAM" run-at Probe.lean "$VERSION" 1 2 'rfl'
"$BEAM" run-at Probe.lean "$VERSION" 1 2 'exact Nat.zero'
```

第一个策略应成功，第二个应失败。两次请求的传输都可能成功，仍要检查 `result.success`、未完成的目标和诊断。试验不会替你保存源文件。文件改动后重新 `sync`，查看 `result.readiness.save_ready` 和 `result.diagnostics.counts`。可以保存并不排除占位证明。

若自己启动过服务，在允许结束时用同一入口停止并检查 `status` 已变成 `absent`，再按项目约定构建。

## MCP 试一次

用实际连接和它公布的参数。工作区请求传入 `workspace`，其 `root` 为临时工程实际根目录。`lean_sync` 的 `path` 设为 `Probe.lean`。若需完整诊断，把检测结果中 `sync_fields` 的字段逐项加到输入。取得新版本后，用 `lean_run_at` 在同一文件的 `line=1`、`character=2` 处提交 `text`。检查结构化结果与错误字段。确认不再使用自己创建的工作区后，用 `lean_drop_workspace` 核对 `dropped`。
