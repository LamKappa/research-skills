# Set up a new project

The skill folder provides instructions and tools. To coordinate real sessions, install the project runtime, initialize a database and review the hooks. You can do this from `skills/cowork` in a checkout or from the extracted skill folder.

Use macOS or Linux with Python 3.11 or later and the standard `sqlite3`, `tomllib` and `fcntl` modules. Leave paused projects, existing coordination databases and the distribution directory untouched.

## Try it without installing

```sh
python3 -B scripts/demo.py
```

The [demo](../scripts/demo.py) simulates routing, focus protection, delivery and user notes in a disposable project. The field `actual_codex_clients_started` should be 0. The expected `doctor_adapter_status` is `unverified_degraded` even when all demo checks pass. Only a separate trial with a real client can confirm integration.

## Check the target and interpreter

Set `PROJECT` to the absolute path of a folder you have created for a new project. Inspect the [two-role configuration](../examples/pair.toml) and create the goal file `GOAL.md` in the project. From the extracted skill directory, check the standard library and preview the proposed installation.

```sh
python3 -IB -c 'import fcntl, sqlite3, sys, tomllib; print(sys.version)'
CONFIG="$PWD/examples/pair.toml"
python3 -IB install.py --project "$PROJECT" --config "$CONFIG"
```

The first command prints the interpreter version. The last command only previews changes. The generated hook commands refer to the actual interpreter and project path on the installing machine. If either moves, inspect those commands before using the client. Never copy generated hook files from another machine.

## Install the runtime

For other setups, point `CONFIG` at a reviewed [research group](../examples/minimal.toml), [writing group](../examples/writing.toml) or [four-person team](../examples/team.toml) file instead. Create the goal files named by that configuration and repeat the preview with the new path. The installer leaves goal contents alone.

The preview leaves the target untouched. Review `project`, `changes`, `warnings` and `plan`. Once the user has authorized installing coordination in that project, substitute the reviewed digest for `PLAN`.

```sh
python3 -B install.py --project "$PROJECT" --config "$CONFIG" --apply PLAN
```

The installer writes a project runtime under `.agents/skills/cowork/` and configuration and entry points under `cowork/`. It merges a managed section into `AGENTS.md`, adds project hooks in `.codex/hooks.json` and extends `.gitignore`. A project-local backup preserves the previous entry files. Installation leaves global configuration, hook trust and session identity unchanged.

The managed runtime file list excludes `install.py` and the source templates. If you initially copied the whole distribution into this project, those extra files may still be present. Keep the original distribution for new projects. Check already tracked files before sharing a project, since ignore rules cannot remove earlier commits.

## Initialize inside the target project

After applying the plan, change to the target project before running any launcher.

```sh
cd "$PROJECT" || exit 1
python3 -B cowork/tools/cowork.py init
python3 -B cowork/tools/cowork.py doctor
python3 -B cowork/tools/cowork.py overview
```

Then follow [client integration](INTEGRATION.md). Keep project state, backups and machine-specific hook definitions out of distributed skill packages.
