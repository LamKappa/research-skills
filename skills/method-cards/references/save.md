# 保存一张方法卡

保存脚本适用于 macOS 和 Linux。它只处理用户指定的一个 Markdown 文件。卡片需要一级标题和正文，大小不超过 256 KiB。输入草稿放在库外，使用 UTF-8。新建库时先在用户允许的位置准备一个空目录。以下演练只向新的临时目录写入示例，当前目录为技能目录。

```sh
CARDS="$(mktemp -d)"
python3 -B scripts/write_card.py --library "$CARDS" \
  --file endpoint.md --draft examples/cards/common-time.md
```

输出中 `saved` 为 `false`，检查 `diff` 中的标题、前提、出处、隐私信息和目的文件。把刚才核过的 `plan` 填到下一步。计划只适用于同一目录、相同目标和相同内容。

```sh
python3 -B scripts/write_card.py --library "$CARDS" \
  --file endpoint.md --draft examples/cards/common-time.md --apply PLAN
python3 -B scripts/cards.py --library "$CARDS" --term '左端点'
python3 -B scripts/cards.py --library "$CARDS" --term '共同选择'
python3 -B scripts/cards.py --library "$CARDS" --card endpoint.md
```

修订时先打开原卡，在库外准备修改稿。预览和保存两步都加 `--replace OLD_SHA256`，值取自这次原卡读取结果。程序在同一目录加写入锁并在替换前复核旧摘要。发现内容或路径有变化时先重新阅读。其他编辑器不遵守本工具的锁，避免同时修改。需要保留历次版本时使用已有版本管理或另存新文件。

目录查询会自动发现新卡。限定索引的查询只读索引列出的内容。脚本给出以库根为基准的索引行建议，默认不修改任何索引。需要收录时先确认索引路径、相对链接和允许的编辑范围。
