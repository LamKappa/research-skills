# Research Skills · 数学研究技能

[English](README.md)　·　[下载单项技能](https://github.com/LamKappa/research-skills/releases/latest)　·　[试一个例子](#试一个例子)　·　[按需安装](#按需安装)　·　[测试与打包](#测试与打包)　·　[许可](#许可)

仓库默认使用英文。可以直接用中文调用技能，资料和回答也可以用中文。从查找原始资料到复算结果，八个技能可以单独使用。每个目录都有一份 `SKILL.md`、配套脚本和可公开的示例。先读一个例子就能判断它是否适合自己的项目。

| 我想做什么 | 选这个技能 | 可以直接这样问 |
| --- | --- | --- |
| 找到相关研究的原文 | [github-search](skills/github-search/SKILL.md) | 从问题定义出发查 GitHub。哪些原文真的覆盖了我的情形？ |
| 看出证明卡在哪里 | [research-route-review](skills/research-route-review/SKILL.md) | 两个方案都需要哪条未证推导？什么反例能区分它们？ |
| 查方法或把论证制成卡片 | [method-cards](skills/method-cards/SKILL.md) | 把这次反例整理成可检索的卡，先给我看草稿。 |
| 接着上次的研究往下做 | [research-archive](skills/research-archive/SKILL.md) | 找回最近一次失败的尝试，看看后来有没有更正。 |
| 算出结果并能复算 | [reproducible-computation](skills/reproducible-computation/SKILL.md) | 从已完成的分段继续，最后用独立公式复算。 |
| 使用 Lean 计算证书规范 | [lean-certificate-batch](skills/lean-certificate-batch/SKILL.md) | 按[完整通用规范](skills/lean-certificate-batch/standard/CertificateRules.v1.0.md)制定检查计划，复验原记录并核对传递公理。 |
| 把已有结果写成论文 | [research-paper-writing](skills/research-paper-writing/SKILL.md) | 用[写作规范](skills/research-paper-writing/references/writing-standard.md)整理证明，按[27 项量表](skills/research-paper-writing/references/rubric.md)自评或比较稿件。 |
| 协调同一项目的多个会话 | [cowork](skills/cowork/SKILL.md) | 哪些问题还在等答复？只查看状态，不加入会话。 |

## 试一个例子

**三门课两两都能约到共同的时间，能保证三门课一起开会吗？**

| 课程 | 周一 | 周二 | 周三 |
| --- | :---: | :---: | :---: |
| A | ✓ | ✓ | |
| B | | ✓ | ✓ |
| C | ✓ | | ✓ |

A 和 B 能选周二，B 和 C 能选周三，A 和 C 能选周一。没有一列三门课都有空。若可用时间都是同一时间轴上的非空闭区间，情况就变了。取三个左端点中最晚的一个，另外两个区间都必须延伸到这个时刻。C 恰好跳过了周二。

以下命令在仓库根目录运行，用自带的教学数据，不联网，也不用安装技能。

```sh
python3 -B skills/method-cards/scripts/cards.py --demo --term 'common time'
python3 -B skills/research-route-review/scripts/check_route.py \
  --project-root skills/research-route-review/examples --plan 'handoff.md#sets'
```

第一条找出[三集合反例](skills/method-cards/examples/cards/pairwise.md)和[端点构造](skills/method-cards/examples/cards/common-time.md)。第二条解释为什么应停用原判据。将 `#sets` 改成 `#intervals`，可看[补上条件后的推导](skills/research-route-review/examples/evidence.md)。也可以用[离线检索样本](skills/github-search/references/search.md)复现查资料时最容易犯的错，把两行中不同模型的结论拼在一起。

### 再试两个离线示例

下面两条命令分别读取[完整计算证书规范](skills/lean-certificate-batch/standard/CertificateRules.v1.0.md)、检查区间调度教学稿。两者都无需安装 Lean 或 TeX。若要实际验证证书，可用已有 Lean 4 工具链运行[装箱示例](skills/lean-certificate-batch/examples/packing/walkthrough.md)，从通用正确性证明一直检查到下游导入与逐定理公理审计。

```sh
python3 -IB skills/lean-certificate-batch/scripts/batch.py standard
python3 -IB skills/research-paper-writing/scripts/papercheck.py \
  --root skills/research-paper-writing --tex examples/intervals.tex \
  --map examples/intervals.json --brief
```

也可直接复算[示例评阅表](skills/research-paper-writing/examples/intervals-review.json)。这里有三项材料未提供，剩余权重为 90，折算总分为 92.78。还有一条待澄清意见。脚本按已填的判断算分，数学正确性由读者另行核查。

```sh
python3 -IB skills/research-paper-writing/scripts/panel.py --single --standard \
  --root skills/research-paper-writing/examples --paper A=intervals.tex --vote intervals-review.json
```

以上命令从仓库根目录运行。只下载一个技能时，请在解压后的技能目录中按 `SKILL.md` 操作。

## 按需安装

在[发行页](https://github.com/LamKappa/research-skills/releases)下载所需技能的 ZIP 和 `SHA256SUMS`。核对摘要后解压，保留完整目录。也可以克隆仓库后使用自带的安装工具。

```sh
git clone https://github.com/LamKappa/research-skills.git
cd research-skills
```

使用 Python 3.11 或更高版本。脚本只用标准库。完整测试和文件锁功能面向 macOS、Linux。Lean 工具和真实的多会话接入各有额外前提。不了解某个脚本时先查看源码。

在[支持项目技能的客户端](https://developers.openai.com/codex/skills/)中，可将选中的整个技能目录放在项目的 `.agents/skills/` 下。下面的安装工具默认只预览。把 `PROJECT` 设为已有目标项目，再从仓库根目录运行。

```sh
python3 -B tools/skills.py list
python3 -B tools/skills.py install method-cards --project "$PROJECT"
```

检查输出中的 `destination`、`files` 和 `plan`。需要安装时，把 `PLAN` 换成刚刚核对的摘要。工具会拒绝覆盖同名目录。只复制选中的技能，保留用户已有配置。

```sh
python3 -B tools/skills.py install method-cards --project "$PROJECT" --apply PLAN
```

让客户端重新发现项目技能后，可用 `$method-cards` 指定调用。没有专用客户端也能直接运行各目录的 Python 示例。

### 各技能需要什么

- **方法卡与研究档案**　可从空目录开始。[方法卡](skills/method-cards/references/save.md)使用普通 Markdown，[研究档案](skills/research-archive/references/records.md)使用独立 SQLite 文件。两者不自动寻找私人笔记。
- **检索、审查与计算**　在线检索使用 GitHub 的公开接口。路线审查读取指定目录内的交接和相关 Markdown。计算工具执行显式选定的可信程序，见[分段与恢复](skills/reproducible-computation/references/runner.md)。
- **Lean 计算证书批次**　新项目可[采用随包规范](skills/lean-certificate-batch/references/adoption.md)，已有项目沿用获准的规范目录或可信读取器。冻结批次按原绑定复验。
- **研究论文写作**　内含[写作规范](skills/research-paper-writing/references/writing-standard.md)、[可编辑 A4 模板](skills/research-paper-writing/assets/paper.tex)、[评分细则](skills/research-paper-writing/references/rubric.md)、[单稿和多稿算分演练](skills/research-paper-writing/references/panel.md)及[只读检查](skills/research-paper-writing/references/checks.md)。只有[实际排版](skills/research-paper-writing/references/paper-style.md)需要 TeX。
- **Cowork**　可先在临时环境运行 `python3 -B skills/cowork/scripts/demo.py`。启用项目 Hooks、数据库和会话协作需要另按[新项目安装说明](skills/cowork/references/INSTALL.md)操作。演练不启动真实客户端。

## 测试与打包

```sh
python3 -B tools/skills.py check
python3 -B tools/skills.py test
python3 -B tools/skills.py build --out dist
```

`check` 按[清单](catalog.json)检查文件、摘要和本地引用。`test` 在临时目录使用合成材料，GitHub 请求由测试替身提供。`build` 生成单技能 ZIP 和 `SHA256SUMS`。选择新的输出目录，可重复加 `--skill 名称` 只打包指定项。解压后每包只有一个技能目录，附完整许可。

摘要可检查内容是否一致。请从可信来源取得仓库和清单。运行记录可能包含原始材料和本机信息，分享前请单独检查。

## 许可

自写部分可任选 [MIT](LICENSE-MIT) 或 [Apache-2.0](LICENSE-APACHE)。Cowork 及配套测试保留 MIT。详见[来源与改动](THIRD_PARTY.md)。

## 数学证明稿与局部检查

新版提供[15 项数学证明量表](skills/research-paper-writing/assets/panel-math.json)、[数学证明](skills/research-paper-writing/references/mathematics.md)、[英文数学行文](skills/research-paper-writing/references/english.md)、[实验及数值证据](skills/research-paper-writing/references/experiments.md)和[中点短札](skills/research-paper-writing/examples/midpoint.tex)。保留算法稿 27 项评分与旧例，可用 `--math-standard` 选择数学量表。`papercheck.py` 可定位英文续句、字面符号、特定定理环境及声明关联证明的改动；不代替数学审核。
