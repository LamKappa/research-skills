# Set up a new project

The skill folder provides instructions and tools. To coordinate real sessions, install the project runtime, initialize a database and review the hooks. You can do this from `skills/cowork` in a checkout or from the extracted skill folder.

Use macOS or Linux with Python 3.11 or later and the standard `sqlite3`, `tomllib` and `fcntl` modules. Leave paused projects, existing coordination databases and the distribution directory untouched.

## Try it without installing

```sh
python3 -B scripts/demo.py
```

The [demo](../scripts/demo.py) simulates routing, focus protection, delivery and user notes in a disposable project. The field `actual_codex_clients_started` should be 0. The expected `doctor_adapter_status` is `unverified_degraded` even when all demo checks pass. Only a separate trial with a real client can confirm integration.

## Install the runtime

Choose an existing directory for the new project. Set `PROJECT` to its path. Set `CONFIG` to a reviewed TOML file. Start with a [pair](../examples/pair.toml), a [research group](../examples/minimal.toml), a [writing group](../examples/writing.toml) or a [four-person team](../examples/team.toml). Create any goal files named by the configuration, normally `GOAL.md`. The installer leaves their contents alone.

```sh
python3 -B install.py --project "$PROJECT" --config "$CONFIG"
```

The preview leaves the target untouched. Review `project`, `changes`, `warnings` and `plan`. Once the user has authorized installing coordination in that project, substitute the reviewed digest for `PLAN`.

```sh
python3 -B install.py --project "$PROJECT" --config "$CONFIG" --apply PLAN
```

The installer writes a project runtime under `.agents/skills/cowork/` and configuration and entry points under `cowork/`. It merges a managed section into `AGENTS.md`, adds project hooks in `.codex/hooks.json` and extends `.gitignore`. A project-local backup preserves the previous entry files. Installation leaves global configuration, hook trust and session identity unchanged.

The installed runtime omits the installer. Use the original distribution for new projects. Check already tracked files before sharing a project, since ignore rules cannot remove earlier commits.

## Initialize inside the target project

```sh
python3 -B cowork/tools/cowork.py init
python3 -B cowork/tools/cowork.py doctor
python3 -B cowork/tools/cowork.py overview
```

Then follow [client integration](INTEGRATION.md). Keep project state, backups and machine-specific hook definitions out of distributed skill packages.
