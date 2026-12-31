# 查询与取件

命令以技能目录为起点。建议把保存查询和外部材料的目录设在仓库外，搜索记录会包含查询原文和搜索时间。以下 `OUT` 是一个新建的临时目录。命令逐条执行，先读上一步结果再选候选。

## 离线试一次

```sh
python3 -B scripts/triage_markdown.py examples/catalog.md \
  --require 'pairwise intersection' --prefer 'closed intervals' --caution 'arbitrary'
```

预期有两行。第 7 行的区间条目在前，第 8 行的任意集合仍然保留。打开对应文件，第一项有额外假设，第二项给出反例。改为两个 `--require` 分别指定 `closed intervals` 和 `arbitrary`，应返回零条。它们在不同行。

## 在线查仓库

```sh
OUT="$(mktemp -d)"
python3 -B scripts/search_repositories.py '"pairwise intersection" in:readme' \
  --pages 2 > "$OUT/search.json"
```

[仓库搜索](https://docs.github.com/en/search-github/searching-on-github/searching-for-repositories)可限定 README。可另试 `"Helly property" in:readme` 或 `--sort updated`，分别记录。需要查嵌套正文时在[网页代码搜索](https://docs.github.com/en/search-github/github-code-search/understanding-github-code-search-syntax)试 `content:"pairwise intersection" path:*.md`，另记来源。

[分页脚本](../scripts/search_repositories.py)自动限定公开仓库，默认匿名。仅在已有权限适用时显式加 `--use-env-auth` 读取已有环境变量。脚本不跟随重定向。`query_pages_exhausted` 只表明本次查询的页链读完。退出码 2 时读 JSON 的 `status`、`flags` 和已返回的页。总量过大时，按互不重叠的创建日期范围拆分。[REST 搜索](https://docs.github.com/en/rest/search/search)单次查询最多提供 1,000 条。遇限流按响应的时间提示停止并稍后再查。

## 只取看中的条目

```sh
python3 -B scripts/fetch_readmes.py "$OUT/search.json" "$OUT/papers" --candidate 1
```

只在第一项相关时使用这个例子。`--candidate` 可重复，指向保存列表里从 1 起算的位置。`observed_rank` 是去重前的名次。省略选择时按顺序尝试，单轮默认 5 仓，最多 12 仓。[取件程序](../scripts/fetch_readmes.py)使用 macOS 或 Linux 文件锁，匿名确认仓库身份、默认分支提交和该提交下的 README。第一次写入需提供一个尚不存在的目录。`--resume` 复用相同记录、目录和候选，先核对旧文件。可用 `--cache` 指向自己控制的独立目录，只复用同一提交的内容。访问失败不等于不存在。

按 `manifest.json` 的 `triage_order` 选取已取到的文件，并按该顺序传给筛选程序。只有首项成功取回时才使用下列文件名。

```sh
python3 -B scripts/triage_markdown.py "$OUT/papers/0001.md" --require 'intersection'
```

`file` 表示本次传给筛选器的输入序号，遇到失败的候选时留意和 `candidate` 的差别。`--require` 可重复，按同时满足筛选，优先和警示词只改变排序。每文件最多读 2 MB。退出码 2 表示至少一份未能正常处理。摘录可能截断，引用前回到原文，用固定提交下的路径和行号复核。相对链接从原 README 的仓内位置解析，保留同一提交，拒绝越界链接。
