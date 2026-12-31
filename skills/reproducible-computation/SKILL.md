---
name: reproducible-computation
description: "Run, verify and resume mathematical or scientific computations. Choose exact or numerical methods, record input and code identity, and check completed intervals. 用于需要可靠数值、分段恢复或可复算记录的数学计算。"
license: MIT OR Apache-2.0
---
# 可复算的数学计算

交付用户要求的具体数值、对象或实验结论，并交代它在哪些条件下可信。小问题可直接计算。需要复算、长时运行或交接时，保存能重现结果的输入、程序、运行环境和检查依据。

## 确定怎么算

1. 写清输入域、端点是否包含、结果类型、单位和允许误差。先找能降维、化简或排除无解的数学结构。估算时间、内存和输出长度，必要时先试几个能代表不同成本的输入。
2. 能精确计算时用整数、有理数或合适的符号方法。数值计算按误差来源决定精度，用残差、增精度或独立方法检查。要求严格界时需要带方向的误差控制。参阅[方法选择](references/methods.md)。
3. 延续项目已有的计算环境，按任务选择可信且可用的工具。用户指定接口时核实实际调用成功。切换工具要解释兼容性，说明尚未完成的要求。不要因某台机器的习惯强制选择后端。
4. 对运行结果做与风险相称的核对。区分程序成功结束、产物完整、独立算法吻合和一般命题已证明。实验支持的范围要写准确。

## 分段与恢复

适合独立整数区间、能够用 Python 标准库完成的任务，可用[分段工具](scripts/compute.py)。先看[输入约定与边界](references/runner.md)。它只运行用户允许执行的本地程序。多文件、带外部依赖、GPU 或专门软件的实验沿用项目已有入口，仍须核对输入、版本、覆盖范围和复算方法。

在技能目录运行下面的例子。`WORK` 是新临时目录。第一次刻意在两段后停止，退出码 3。第二次只算未完成的两段。

```sh
WORK="$(mktemp -d)"
python3 -B scripts/compute.py run --program examples/squares.py --checker examples/check_squares.py \
  --input examples/input.json --out "$WORK/squares" --start 1 --stop 1001 --size 300 --combine sum-int --limit 2
python3 -B scripts/compute.py run --program examples/squares.py --checker examples/check_squares.py \
  --input examples/input.json --out "$WORK/squares" --start 1 --stop 1001 --size 300 --combine sum-int --resume
python3 -B scripts/compute.py verify --out "$WORK/squares"
```

[分段求和](examples/squares.py)与[闭式核对](examples/check_squares.py)在[示例输入](examples/input.json)上都应得到 333833500。`verify` 只用已有分段重算汇总并检查文件，不执行外部代码。若要重新验证方法本身，另选目录从头运行，或使用另一种算法。
