---
name: lean-beam
description: "Use Lean Beam in an existing Lean 4 project. Detect the project toolchain and matching CLI or MCP guide, inspect diagnostics, try tactics and verify saved changes."
license: Apache-2.0
---
<!-- Modified for Research Skills. Copyright (c) 2026 Lean FRO LLC. Author: Emilio J. Gallego Arias. -->

# Lean Beam

Identify the Lean compiler and Beam installation used by this project. Preserve its toolchain pin, build procedure, active sessions and chosen interface. Inspect capabilities when the guide is missing. Quote the exact diagnostic when it matters and explain it in the user's language.

## Choose an interface

**Connected MCP server.** Read the tool list on the current connection. Compare `beam_version` with the project. When `beam_skill` is available, call it with an empty object and read the returned `markdown`. Fetch individual topics as needed. Let that connection manage its workspaces. A busy server or an incomplete tool list leaves guide availability unknown.

**Command line.** Locate the project from a package directory, source file or subdirectory. Set `DETECT` to the path of this skill's [discovery script](scripts/detect.py). The first command only locates files. Once the installation is trusted, use `--probe` to query its versions and guide, then `--print-guide` to read the selected instructions.

```sh
python3 -B "$DETECT" --project . --show-paths
python3 -B "$DETECT" --project . --probe --show-paths
python3 -B "$DETECT" --project . --probe --print-guide
```

For multiple packages, overrides, custom commands or a standalone SDK, read [toolchain selection](references/discovery.md). Prefer the guide supplied by the selected installation. When it lacks a built-in guide, use the [compatibility guide](references/compatibility.md) only if the current CLI help or MCP tool schemas describe the required operations. Follow the detected `sync_args` or `sync_fields`. A version label alone does not determine those arguments.

## Probe, edit and verify

1. Confirm the workspace and saved file. Reuse an existing owner. Start a CLI owner only if the project requires and permits it.
2. Sync the saved file. Keep the document version, diagnostics and current goals. Bind every probe to the latest version. A successful probe tests a proposed change. Apply the actual source edit separately, save it and sync again.
3. Report transport success, tactic success, remaining goals, source edits and build status separately. Inspect placeholders and new assumptions. For a formal replay, use the project's approved build on the exact source version.
4. Release only resources you own and are authorized to close. Check the shutdown or drop result. Preserve sessions belonging to other users or tasks.

[Small test theorem](examples/Probe.lean) · [Source and modifications](NOTICE)
