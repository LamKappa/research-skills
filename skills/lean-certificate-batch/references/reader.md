# Connect a project-owned rules reader

Use the directory protocol unless the project already exposes a trusted executable. Select it explicitly by absolute physical path with `--reader`. No program in the current project is chosen automatically. This mode runs code with your user permissions. Review the executable and its dependencies before use.

```sh
python3 -IB "$BATCH" start --reader "$READER" --record rules.json
python3 -IB "$BATCH" replay --reader "$READER" --record rules.json
```

The adapter runs in the executable's parent directory, without a shell and with a minimal environment. Its standard input is closed. Use a project-controlled wrapper if additional environment or working directory setup is necessary. The helper sends only the following arguments. It never passes the batch directory, receipt path or manuscript.

| Request | Arguments after the executable |
| --- | --- |
| Current metadata | `problem rules --json` |
| Current text at a particular digest | `problem rules --expect DIGEST` |
| Exact historical metadata | `problem rules --at VERSION --expect DIGEST --json` |
| Exact historical text | `problem rules --at VERSION --expect DIGEST` |

A metadata response contains `version`, `sha256`, `document`, `selector`, `lean_commit`, `audit_sha256` and `permitted_axioms`. See [the field descriptions](rules.md). The executable is responsible for verifying its actual audit material and the authority of its data. The response contains no separate `audit` path.

The first header line of a text response ends with the exact version and relative document path as separate tokens. Avoid spaces in document names when using this interface. The second line contains `SHA-256` and the lowercase digest. A blank line separates the header and the exact UTF-8 bytes. Use LF for header line endings.

```text
current v3 rules/v3.md
SHA-256 DIGEST

Full rules text, with its original line endings.
```

Metadata is re-read before accepting the response. When activation races with a fresh read, the helper makes at most three current-text attempts and only retries after observing changed metadata. Historical reads never fall back to the current version. A failed or timed-out reader, mismatched header, changed trust record or incomplete body produces no usable binding.
