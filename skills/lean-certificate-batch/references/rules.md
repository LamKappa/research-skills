# A portable rules directory

To adopt the [complete public standard](../standard/CertificateRules.v1.0.md) directly, follow [the initialization guide](adoption.md). This page covers custom project policies and older versions.

Use a directory approved by the project owner. It holds a UTF-8 `index.json`, a complete UTF-8 rules document for every retained version, and the exact audit file or a manifest of the audit files. A digest can establish consistency with that index. Verify the authority of the index separately, for example against the project's reviewed commit.

The [teaching index](../examples/rules/index.json) has two entries. The [first](../examples/rules/v1.md) and [second](../examples/rules/v2.md) documents deliberately share a [synthetic checklist](../examples/rules/review.txt). The selector and revision in this example identify no real compiler. Keep teaching and production data separate.

## Prepare an entry

Assume the project has approved `rules/v3.md` and `audit/review.py` under `RULES`. Use the actual selector and verified compiler revision. Pass `--axiom` once per allowed assumption. Omitting it declares an empty list. The helper reads bytes and prints an entry without executing the audit file.

```sh
python3 -IB "$BATCH" describe --rules-dir "$RULES" \
  --version v3 --document rules/v3.md --audit audit/review.py \
  --selector "$TOOLCHAIN" --lean-commit "$LEAN_REVISION" \
  --axiom propext
```

The axiom above is illustrative. Use the actual project policy. The helper neither infers Lean's dependencies nor obtains permission to use any assumption.

Place the reviewed entry in the `versions` array of an index with `schema` equal to `certificate-rules/v1`. Set `active` to the approved version name. The project owner controls additions and activation. Keep old entries and their source bytes available. Never reuse a version for changed rules.

| Field | Meaning |
| --- | --- |
| `version` | Lowercase v followed by decimal components, such as `v3` or `v3.1` |
| `document` and `sha256` | Relative Markdown path and lowercase SHA-256 of its exact bytes |
| `selector` and `lean_commit` | The project's chosen toolchain and recorded compiler revision |
| `audit` and `audit_sha256` | Relative path to audit material and its byte digest |
| `permitted_axioms` | A list of distinct permitted names |

Use ordinary files and existing directories. Rules paths cannot be absolute, hidden, linked or contain parent traversal. The reader checks the policy, audit bytes and index twice. It rejects duplicate fields, duplicate versions and inconsistent reads. If the audit material is a manifest, the reader verifies the manifest's bytes. The project must still check each file named in it.

## Keep a receipt

The default location for a rules directory is `./certificate-rules`. An explicit `--rules-dir` can be outside the batch directory. A receipt must stay under the caller's working directory. Its parent must already exist. The reader publishes a complete new receipt and refuses to overwrite an existing file, including during concurrent starts.

`--json` returns `rules` and `body`. The body includes its original line endings. Encode it as UTF-8 before comparing its digest. Ordinary output begins with one metadata line and a blank line followed by the original document. The optional receipt holds only the seven metadata fields, omitting the audit path. Store it alongside the project's batch identifier and evidence. A receipt contains no copy of the full policy.

The file reader limits metadata to 1 MiB, the rules to 16 MiB and the audit file to 64 MiB. An unavailable historical file is an error. Work on other authorized tasks can continue independently.
