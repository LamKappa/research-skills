# Save, retrieve and exchange research records

Each archive is a local SQLite file. Keep it in a private location authorized for evidence storage. The file has no built-in encryption. Avoid copying a live database during writes. One entry holds at most 16 evidence files with a combined limit of 16 MiB.

## Draft a record

Start with the [example JSON](../examples/sets.json). Use 1–63 lowercase letters, digits, underscores or hyphens for `id` and `topic`, starting with a letter or digit. Write a concise `title`, a precise `claim`, the `conditions` it depends on, its `limits` and a concrete `next` step. List `evidence` files relative to the draft's directory, or supply an empty list. The database keeps copies of the actual bytes.

| Kind | Purpose and extra fields |
| --- | --- |
| `note`, `attempt`, `handoff` | A working note, one attempt or a handoff. For a failure include its input and failure point |
| `claim`, `counterexample` | A claim with its scope, or the precise inference an example refutes |
| `correction` | `replaces` names a current entry on the same topic. The earlier version remains retrievable |
| `review` | `target` names an entry on the topic. `verdict` is `supports`, `objects` or `inconclusive`. Describe the evidence examined |
| `received` | Only created by `receive`. External corrections and assessments remain separate from local decisions |

## Apply the preview and read it back

Run these commands from the skill directory after creating `WORK` and previewing the example in [the skill](../SKILL.md). Replace `PLAN` with the digest you reviewed for that draft, evidence and archive.

```sh
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" add examples/sets.json --apply PLAN
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" resume --topic meetings
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" find 'pairwise intersection'
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" show meeting-01
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" verify
```

`find` searches record fields and filenames, including historical entries. `resume` excludes superseded entries. Both return the newest records first, ten at a time by default. When `more` is true, pass `next_offset` as `--offset` with the same query and add `--head HEAD` before the subcommand. Restart at the first page if the head changes.

`show` checks one entry's attachments. `verify` checks the entire archive. Retaining an earlier head separately can help detect a rollback. A digest chain alone cannot identify the author.

## Recover the local layout

```sh
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" restore meeting-01 --out "$WORK/restored"
```

`restore` writes the selected attachments into a new directory, preserving their relative names. If a handoff cites another file, include both in the original record relative to the same root. The restored directory can then be used to replay the checks. The tool follows no additional references and executes no attachment.

## Exchange a single entry

These commands use the first entry before any correction. After a correction, substitute the current ID shown by `resume`. `show` and `restore` can still read the older ID. New reviews, exports and subsequent corrections require a current ID.

```sh
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" export meeting-01 --out "$WORK/one"
python3 -B scripts/archive.py --db "$WORK/notes.sqlite" receive "$WORK/one/record.json" --id received-copy
```

`export` writes to a new local directory. It numbers the attachments and keeps their exact bytes. Contents or metadata can still identify people or projects. Check the material and sharing permissions separately. Numbering breaks original relative links. To share a runnable set of linked files, first prepare and review a public path mapping.

`receive` previews the incoming record under a fresh local ID. After review, supply the matching `--apply PLAN`. An imported entry preserves the names received. It cannot reconstruct earlier names. To inspect an older local entry, use `show` with its original ID.

## Append a correction

The [correction example](../examples/sets-correction.json) keeps the same counterexample and clarifies the scope by including the separate interval argument. Start from a notebook in which `meeting-01` is still current.

```sh
python3 -IB scripts/archive.py --db "$WORK/notes.sqlite" add examples/sets-correction.json
```

Inspect the replacement ID and both evidence files. Substitute the new preview digest for `PLAN` only if the proposed change is correct.

```sh
python3 -IB scripts/archive.py --db "$WORK/notes.sqlite" add examples/sets-correction.json --apply PLAN
python3 -IB scripts/archive.py --db "$WORK/notes.sqlite" resume --topic meetings
python3 -IB scripts/archive.py --db "$WORK/notes.sqlite" show meeting-01
python3 -IB scripts/archive.py --db "$WORK/notes.sqlite" find 'pairwise intersection'
python3 -IB scripts/archive.py --db "$WORK/notes.sqlite" verify
```

The current record is `meeting-01-revised`. The old one points to its successor in `superseded_by`. The search still returns both. An existing review of the old copy stays attached to it. Use a fresh ID and the revised target for any new review.
