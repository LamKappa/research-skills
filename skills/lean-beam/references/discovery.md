# Discover the project's Lean and Beam installation

The helper uses the Python 3.11 standard library. Set `DETECT` to the path of `scripts/detect.py` in this skill. Use the same selection criteria if working manually.

## Automatic selection

Starting at `--project`, locate the nearest Lake package and applicable `lean-toolchain`, stopping at a Git root. Check the existing Elan configuration for overrides. If an override conflicts with the pin, the helper returns `check_needed`. It prefers a matching installed toolchain and avoids invoking Elan proxies that could install software.

The helper does not search sibling projects or run scripts discovered inside a project automatically. The default mode only locates files. `--probe` queries the chosen executables for version and guide information. It does not start a Beam owner or install dependencies. Explicit wrappers are executable code. Check them before running them. `--show-paths` is for local troubleshooting and can reveal private paths.

## Explicit installations and project wrappers

For an existing SDK that contains `bin/lean` and `bin/lean-beam`, supply the SDK root.

```sh
python3 -B "$DETECT" --project "$PROJECT" --sdk "$SDK" --probe
```

If the project provides a trusted command, specify its executable and fixed arguments. Place `--beam-command` last. The helper runs the argument array directly and resolves relative paths from the selected package root. Substitute the actual project command for the example below.

```sh
python3 -B "$DETECT" --project "$PROJECT" --probe --lean "$COMPILER" \
  --beam-command ./bin/tools beam
```

The checks compare the project pin, the selected compiler and Beam's bundled Lean. Release candidates are distinct from stable releases. When both tools report compiler commits, these must agree as well. Named toolchains such as custom aliases or nightlies need a matching installed identity. If resolution fails, inspect the actual project selector. A wrapper without `--lean` can leave `compiler_checked` false. Version agreement alone does not establish that the workspace loads.

## MCP

Use the actual connection. For an optional local classification, pass a JSON object on standard input to `python3 -B "$DETECT" --project . --mcp`. Put the complete, paginated list of tool definitions in `tools` and the structured result of `beam_version` in `version`. The helper does not start a server or send requests.

If the guide is `native`, still call `beam_skill` on that server. If the guide is absent, provide input schemas for synchronization, probing and dropping a workspace. The helper derives supported diagnostic arguments from those schemas. Never substitute CLI state for the live server's project or document version.

## Interpret the result

| Status | Next step |
| --- | --- |
| `located` | Check that the selected installation is trusted before probing |
| `guide_selected` | Read the selected guide and confirm the actual workspace |
| `check_needed` | Inspect `reason` and resolve the mismatch before using Beam |

When the CLI explicitly reports that `skill` is unknown, the helper checks the signatures printed by `--help`. The [compatibility guide](compatibility.md) covers a conservative subset of operations. Consult the selected installation's own documentation for other commands.

For missing installations, unresolvable aliases or interface conflicts, consult [Beam setup](https://github.com/leanprover/lean-beam/blob/main/docs/SETUP.md) and [Elan toolchain management](https://lean-lang.org/doc/reference/latest/Build-Tools-and-Distribution/Managing-Toolchains-with-Elan/). Continue any other authorized Lean work with the project's existing build procedure.
