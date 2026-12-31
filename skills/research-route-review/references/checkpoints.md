# 检查点格式

在交接的 Markdown 正文里写结论和未解决的部分，再附一个语言标识为 `route-checkpoint` 的 JSON 代码块。直接参照[完整例子](../examples/handoff.md)。用 UTF-8，键名不得重复。每个引用使用项目内相对路径。真实研究请另建记录。

| 字段 | 含义 |
| --- | --- |
| `id`、`route`、`candidate` | 文件内唯一的标识、路线、具体版本 |
| `previous` | 首次填 `null`，后续指向实际前序，如 `handoff.md#baseline` |
| `gap_id`、`gap` | 需要证明的关键推导和稳定标识。换名称不会产生新证据 |
| `effect` | `unchanged`、`narrowed`、`closed` 或 `refuted` |
| `evidence` | 数组，每项含 `kind`、`scope` 和 `source`，没有材料时留空数组 |
| `next` | `kind` 与 `action`。测试 `test` 还要说明 `if_holds` 和 `if_fails`，重复 `repeat` 或停止 `stop` 写出实际动作 |
| `review` | 没有独立核查材料填 `null`，有时给原件位置。脚本不会验证审查者身份 |

来源举例为 `{"file":"evidence.md","line":7,"end_line":9}`。行号从 1 开始，包含两端，也可以只给 `line`。请只提供已允许读取的普通文本文件。不要在记录中放入未授权分享的对话和身份资料。

## 证据支持哪一层

- `regression` 是有限检验，`conditional` 依赖额外条件，`local_refutation` 只否定局部断言，`candidate_refutation` 只否定指定候选版本。
- `gap_proof` 用于缩小或闭合某一缺口。反驳关键步骤用 `gap_refutation`，反驳机制用 `mechanism_refutation`。
- `target_proof` 或 `target_refutation` 是关于原目标的主张，需要核对完整量词与原件。
- 申报范围扩大时，`coverage` 给出 `before`、`added`、`remaining` 和 `derivation`。最后一项指向新增推导。把旧证据移到别处不能作为新增证明。

## 多轮续做

连续两轮缺口未变时，在 `next.difference` 写明本次测试会区分什么。停止一条路线时用 `next.restart_if` 记录重开条件。重开需要 `restart.reason` 和新的 `restart.source`。旧记录没有重开条件时补 `restart.condition`。

改走不同机制可用 `fork`，注明 `old_premise` 与 `new_mechanism`，下一步给出可区分的测试。借用外部方法时，`transfer` 分别写 `source`、`mapping` 和 `limit`，即出处、对象对应和适用边界。

## 运行范围

`--project-root` 要指向一个获准读取的研究目录。检查器读取前序和引用的原件，也查看目录内其他可见 Markdown 的检查点以核对是否有遗漏或重复。忽略隐藏目录、符号链接和已安装技能目录。多项无关研究可以分别指定根目录。

`--plan` 给出阅读版，`--brief` 略去空字段，默认给完整 JSON。退出码 0 表示记录可读取，仍需看建议动作。`continue` 表示可以检验下一步，`review` 表示先核对证据，`redirect` 表示换方向，`stop` 表示结束该步骤。它不会修改研究目录、启动任务或替读者证明命题。
