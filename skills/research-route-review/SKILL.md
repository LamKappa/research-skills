---
name: research-route-review
description: "Review a proof strategy or algorithmic research direction. Locate the first unsupported inference, compare competing ideas and decide what test could change the next step. 用于研究路线比较、反例定位和证明交接。"
license: MIT OR Apache-2.0
---
# 审查研究路线

先回答原命题的状态，再定位影响下一步的第一处缺口。一般讨论直接给推导或反例。需要复查多轮记录时才使用检查点。

## 怎样比较两个想法

- **固定问题。** 分清输入、可见信息、量词、允许的平局处理、资源上限和全部输出。独立尝试时先按用户允许的材料提出机制，等允许对照后再看既有方案。
- **定位缺口。** 从结论回溯到第一句缺乏依据的话。多种选择各有见证时，检查能否用同一个见证同时实现。算法从若干候选取最优时，在同一输入和相容的返回上逐一核算。
- **比较新增内容。** 把每条路线尚需的假设写在一起。若仍需同一未证推导，保持同一个缺口标识。新增条件能覆盖哪些原输入？哪些仍未覆盖？局部反例、完整反例、有限实测和一般证明分别说清。
- **找区分性检验。** 优先选择最便宜且确实会改变方向的检验。写出成功接到哪一步，失败排除哪一句。证据已经足够就当场做完。

需要跨领域方法时，先去掉题名，用“谁在什么时刻能看到什么，哪个选择会影响后续”描述障碍。核对原文里的对象、操作和假设。仅有术语相似时保留为类比。遵守本轮允许的查阅范围。

## 怎么给结论

保留原命题、局部引理和具体候选的层次。反例击中某个机制时，指出哪个替代方向仍可行。连续两次没有缩小同一缺口且只打算重复试验时，说明再试一次能检验什么，否则写明重新开始所需的新证据。

若需要长期交接，按[检查点格式](references/checkpoints.md)组织允许保存的材料。运行[只读检查器](scripts/check_route.py)时必须给出一个允许查看其中研究记录的目录。它会查该目录内其他 Markdown 的历史引用。没有整目录读取范围时直接审查给定片段。

## 体验一次

在本技能目录运行以下两条命令，对照[三次记录](examples/handoff.md)与[原始论证](examples/evidence.md)。

```sh
python3 -B scripts/check_route.py --project-root examples --plan 'handoff.md#sets'
python3 -B scripts/check_route.py --project-root examples --plan 'handoff.md#intervals'
```

第一条建议停用一般的两两相交判据。第二条展示闭区间条件下恢复的一部分结论。脚本只检查记录和引用，结论是否由原件推出仍需读者判断。
