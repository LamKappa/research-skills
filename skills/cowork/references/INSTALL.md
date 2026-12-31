# 在新项目中安装 Cowork

先区分两层。把技能目录放到客户端能发现的位置，只提供说明和工具。启用协作另需在目标项目内安装运行文件、初始化数据库及审核 Hooks。也可以直接在本仓库的 `skills/cowork` 中操作，无需预先复制技能。

使用 macOS 或 Linux，Python 3.11 及以上，需要标准库 `sqlite3`、`tomllib` 和 `fcntl`。不要在暂停的项目、已有协作库、技能发行目录或其子目录里初始化新项目。

## 无需安装的演练

```sh
python3 -B scripts/demo.py
```

演练在临时项目中模拟工作范围、重点保护、消息与纠正。输出中的 `actual_codex_clients_started` 应为 0。要复查脚本本身，可以先阅读[演练代码](../scripts/demo.py)。

## 实际接入

在独立的发行目录中操作。选择已有的新项目目录和一份检查过的 TOML 配置。可从[两人复核](../examples/pair.toml)、[三人研究](../examples/minimal.toml)、[写作](../examples/writing.toml)或[四人分工](../examples/team.toml)起步。请按项目实际情况准备配置引用的目标文件，默认是 `GOAL.md`。安装器不会编写这些文件。

```sh
python3 -B install.py --project "$PROJECT" --config "$CONFIG"
```

先核对 `project`、`changes`、`warnings` 和 `plan`。预览不会写入项目。只有获得新项目安装授权才将下列 `PLAN` 换成当前预览里的摘要。

```sh
python3 -B install.py --project "$PROJECT" --config "$CONFIG" --apply PLAN
```

这一步会写入 `.agents/skills/cowork/` 内的运行文件、`cowork/` 中的配置和入口，合并 `AGENTS.md` 与 `.codex/hooks.json`，并补充 `.gitignore`。保留旧入口备份。它不会授予 Hook 信任、修改全局配置或创建任何会话。安装锁和备份也在本项目内。运行副本没有安装器，不能用它再次分发。原先已被 Git 跟踪的文件仍会被跟踪，分享项目前另查变更与历史。

在目标项目根目录运行以下命令。

```sh
python3 -B cowork/tools/cowork.py init
python3 -B cowork/tools/cowork.py doctor
python3 -B cowork/tools/cowork.py overview
```

[客户端接入](INTEGRATION.md)是单独的一步。项目运行目录不应混入可公开分发的技能包。
