# Save or revise one card

On macOS or Linux, prepare a UTF-8 Markdown draft outside the chosen library. Include a level-one title and a nonempty body, up to 256 KiB. The target directory must already exist. For a fresh demo, run the following from the skill directory.

```sh
CARDS="$(mktemp -d "${TMPDIR:-/tmp}/my-cards.XXXXXXXX")" || exit 1
printf '%s\n' "$CARDS"
python3 -B scripts/write_card.py --library "$CARDS" \
  --file endpoint.md --draft examples/cards/common-time.md
```

The printed directory is disposable. For lasting work set `CARDS` to an existing directory you select. The preview reports `saved: false` and a library-relative filename. Check the printed directory or your own `CARDS` value alongside `file` before applying. Review assumptions, citations and the diff for private details. Replace `PLAN` below with the reviewed digest. This plan applies only to the selected directory, target and draft.

```sh
python3 -B scripts/write_card.py --library "$CARDS" \
  --file endpoint.md --draft examples/cards/common-time.md --apply PLAN
python3 -B scripts/cards.py --library "$CARDS" --term 'latest start'
python3 -B scripts/cards.py --library "$CARDS" --term 'common time'
python3 -B scripts/cards.py --library "$CARDS" --card endpoint.md
```

For a revision, read the original and prepare the replacement separately. Pass `--replace OLD_SHA256` to both commands, using the digest returned by the latest read. The writer locks the destination directory and rechecks the old file before replacement. Other editors may ignore the lock. Avoid simultaneous changes and use version control or a new filename if you need a complete history.

To try a revision after the first save, copy the card to a new draft outside the library, change a sentence and set `DRAFT` to that file. Use the `sha256` returned by `--card` as `OLD`. Review the new preview. Set `NEW_PLAN` to its `plan` value. The earlier plan applies only to creation.

```sh
python3 -IB scripts/write_card.py --library "$CARDS" --file endpoint.md \
  --draft "$DRAFT" --replace "$OLD"
```

```sh
python3 -IB scripts/write_card.py --library "$CARDS" --file endpoint.md \
  --draft "$DRAFT" --replace "$OLD" --apply "$NEW_PLAN"
python3 -IB scripts/cards.py --library "$CARDS" --card endpoint.md
```

Directory searches pick up new files automatically. A search limited to indexes sees only listed cards. The writer suggests an index entry relative to the root and leaves all indexes untouched. Confirm the correct relative path before adding it to an index.
