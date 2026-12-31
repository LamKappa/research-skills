# 项目与工具链

把 `DETECT` 设为本技能的 `scripts/detect.py` 路径。检测程序使用 Python 3.11 或以上标准库。工具缺失时仍可按下面的判断顺序检查。

## 自动选择

从 `--project` 指定的文件或目录向上找到最近的 Lake 包及其适用的 `lean-toolchain`，遇到 Git 根就停止。读取项目选择和环境中已有的 Elan 配置。版本覆盖与项目不一致时返回 `check_needed`。优先使用已安装且匹配的 Elan 工具链。没有匹配的目录时，只考虑现有的直接可执行文件，不调用可能下载组件的 Elan 代理。

程序不会搜索相邻项目或任意运行仓库脚本。默认仅定位。`--probe` 执行所选工具的版本查询和指南查询，不启动服务、修改项目或安装依赖。显式指定的包装命令是可执行代码，请先确认其行为。`--show-paths` 只用于本地诊断，分享输出时去掉个人路径。

## 有明确的项目入口时

已知 SDK 的 `bin` 内含 `lean` 和 `lean-beam`，可以直接指定 SDK 根目录。

```sh
python3 -B "$DETECT" --project "$PROJECT" --sdk "$SDK" --probe
```

若团队提供可信的项目命令，显式传入固定参数。`--beam-command` 必须放最后，程序按参数数组调用，不解释 shell 语法。相对命令路径按找到的包根解析。下例只是参数示范，实际文件名由项目决定。

```sh
python3 -B "$DETECT" --project "$PROJECT" --probe --lean "$COMPILER" \
  --beam-command ./bin/tools beam
```

版本检查比较项目所锁版本、实际 Lean 编译器和 Beam 内置的 Lean，发布候选与稳定版分开，双方提供构建提交时也检查提交。自定义工具链、nightly 或 stable 等命名选择必须能解析到对应的本地安装。未能解析时核对项目实际的版本选择，避免把同名或近似版本当成兼容。显式包装命令未提供 `--lean` 时，查看 `compiler_checked`。匹配版本只能帮助选择指南，实际工作区是否可用仍需用选定入口核实。

## MCP

只看当前连接。若要使用辅助分类，可将本次完整工具列表的 `tools` 数组和同次 `beam_version` 的结构化内容分别放在 JSON 的 `tools` 与 `version` 字段，从标准输入交给 `python3 -B "$DETECT" --project . --mcp`。有剩余分页须先读完。分类器不启动服务器，也不发送请求。显示 `native` 时仍需在对应连接上实际读取 `beam_skill`。缺少该工具时，须提供同步、试探和释放工作区三个工具的完整输入声明。检测程序只根据这些声明选择可用字段。MCP 的工作区根、版本和诊断来自该连接，不借用 CLI 的状态。

## 选择依据

原生指南可用时优先使用。只有程序明确报告不认识 `skill` 子命令时才检查 `--help`。读取 `sync` 与 `run-at` 等命令的实际签名，不能通过版本号推断参数。同一个版本标签可能带有不同的接口。仅支持[兼容说明](compatibility.md)中的操作，其他命令继续查所选安装自己的文档。

## 返回值

| 输出 | 接下来做什么 |
| --- | --- |
| `located` | 只定位，尚未运行验证 |
| `guide_selected` | 读取对应指南，确认工作区和项目版本 |
| `check_needed` | 检查 `reason`，避免猜测或切换安装 |

未安装、项目版本冲突、别名无法解析或缺少合适的指南时，保留当前项目，参考[上游安装说明](https://github.com/leanprover/lean-beam/blob/main/docs/SETUP.md)和[Elan 工具链管理](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Managing-Toolchains-with-Elan/)。其他获准的 Lean 工作可以使用项目已有的构建流程。
