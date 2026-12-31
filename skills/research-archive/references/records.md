# 记录与接续

每个数据库是一个本地 SQLite 文件。只在允许保留证据的私有目录使用，避免同步正在写入的文件。文件没有内置加密。单份记录适合小型材料，每条至多 16 份、合计最多 16 MiB。

## 写一项记录

从[示例 JSON](../examples/sets.json)改写。`id` 和 `topic` 用 1 至 63 个小写英文字母、数字、下划线或连字符，首位为字母或数字。`title` 是简短标题，`claim` 写准确命题或观察，`conditions` 写成立条件，`limits` 写边界和未验证项，`next` 写会改变判断的下一步。没有材料时可提供空 `evidence` 数组。其他时候使用相对于草稿所在目录的文件路径，附件内容会存进数据库。

| `kind` | 用途与附加字段 |
| --- | --- |
| `note`、`attempt`、`handoff` | 笔记、一次尝试、阶段交接。失败的尝试要写明输入与失败点 |
| `claim`、`counterexample` | 命题与反例，分别注明适用范围和击中的推导 |
| `correction` | `replaces` 指向同主题的当前记录，原文仍可查 |
| `review` | `target` 指向同主题记录，`verdict` 取 `supports`、`objects` 或 `inconclusive`，正文交代核查范围 |
| `received` | 只从 `receive` 建立。外来结论、评审和更正没有本地生效权限 |

## 预览、保存和回读

从技能目录执行。沿用演练创建的 `WORK`。将 `PLAN` 换成对相同草稿、证据和档案核对过的预览摘要。

```sh
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" add examples/sets.json --apply PLAN
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" resume --topic meetings
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" find '两两相交'
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" show meeting-01
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" verify
```

`find` 查询记录字段和文件名，也保留已更正的历史。`resume` 只列尚未被替换的记录。两者均按新到旧返回，一页默认 10 项。若 `more` 为真，把 `next_offset` 用作下一次 `--offset`，并在子命令前指定 `--head HEAD`。原查询与主题应保持不变。遇到版本变化时重读第一页。`show` 检查选中记录的附件，`verify` 检查全库。保留上次的 `head` 可以发现回退。摘要链不提供作者身份认证。

## 在本地恢复可复查的材料

```sh
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" restore meeting-01 --out "$WORK/restored"
```

`restore` 只向新的本地目录写入选中记录的附件，保留记录里的相对文件名和层级。若交接中的检查点引用另一份文件，存档时应把两份都列为附件，并以交接根目录为相对路径起点。恢复后就可以对同一目录再次运行检查器。仅恢复附带的文件，不追踪链接，也不执行附件。

若资料来自别人，`restore` 恢复的是收件时的名称，无法推测对方重命名前的原始路径。需要共享带相对引用的工程时，另行准备经过核对的公开文件名和路径映射。

## 本地导出与收件

```sh
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" export meeting-01 --out "$WORK/one"
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" receive "$WORK/one/record.json" --id received-copy
```

`export` 不会写入已存在的目录。导出包按顺序重新命名附件，保留原字节。PDF、文档、图像和正文仍可能含个人元数据。导出不构成脱敏或发送许可。`receive` 也先预览，用新的本地 ID，在确认可收录后加 `--apply PLAN`。只导出当前条目的内容，不会跟着其他记录的引用扩展范围。若要查看更正前的记录，可直接按其 ID 使用 `show`。
