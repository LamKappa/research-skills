---
name: lean-beam
description: "Use Lean Beam in an existing Lean 4 project. Detect the project toolchain and the matching CLI or MCP guide, inspect diagnostics, try tactics and verify saved changes. 适用于已有 Lean 工程的交互式证明与诊断。"
license: Apache-2.0
---
<!-- Modified for Research Skills. Copyright (c) 2026 Lean FRO LLC. Author: Emilio J. Gallego Arias. -->

# Lean Beam

先识别这份工程实际使用的 Lean 和 Beam。保留项目锁定的工具链、构建方式、现有会话和用户选定的接口。不要通过改版本、下载依赖或启动第二个服务来试错。

## 选择入口

**已连接 MCP**　直接看本次连接的工具列表和 `beam_version`。对照项目版本后，若提供 `beam_skill`，用空对象读取 `markdown`。如需专题再读对应主题。使用同一连接管理工作区，不另开 CLI 服务。连接忙或工具列表不全时不能推断缺少指南。

**使用命令行**　从工程中的任一子目录定位项目。`DETECT` 指向本技能内的 [scripts/detect.py](scripts/detect.py)。首次运行只定位文件。核实所选安装可信后，用 `--probe` 运行版本命令并检查内置指南，再用 `--print-guide` 读取它。

```sh
python3 -B "$DETECT" --project . --show-paths
python3 -B "$DETECT" --project . --probe --show-paths
python3 -B "$DETECT" --project . --probe --print-guide
```

项目已有专用命令、独立 SDK、版本覆盖、别名或多个包时，按[选择与恢复](references/discovery.md)处理。优先使用所选安装自己的指南。内置指南确实缺失时，只在当前 CLI 帮助或 MCP 工具声明支持所需操作时才按[兼容说明](references/compatibility.md)执行。工具返回 `sync_args` 或 `sync_fields`，不要用版本号推测参数。诊断出差异时给出冲突的两个版本和可用的下一步。

## 试验与落盘

1. 先核对工作区和真实文件，记录正在使用的接口。CLI 已有服务时沿用它。仅在项目要求且允许时启动自己管理的服务。
2. 保存文件后同步，记录文档版本、错误、警告和当前目标。每次试探都绑定最新版本。试探成功后另行修改真实源文件，再同步验证。源文件内容、依赖或工作区发生变化时重新定位。
3. 分开报告请求是否成功、试探是否成立、是否有剩余目标、源文件是否已修改、是否通过实际构建。检查占位证明和新增假设。需要正式复验时遵循项目约定，用与交付版本对应的构建结果。
4. 只清理自己持有且允许释放的资源，确认退出或释放成功。不得关闭其他会话来获得构建权限。

[最小正反例](examples/Probe.lean) · [来源与修改说明](NOTICE)
