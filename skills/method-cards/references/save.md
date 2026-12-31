# Save or revise one card

On macOS or Linux, prepare a UTF-8 Markdown draft outside the chosen library. Include a level-one title and a nonempty body, up to 256 KiB. The target directory must already exist. For a fresh demo, run the following from the skill directory.

```sh
CARDS="$(mktemp -d)"
python3 -B scripts/write_card.py --library "$CARDS" \
  --file endpoint.md --draft examples/cards/common-time.md
```

The preview reports `saved: false`. Review the destination, assumptions, citations and diff for private details. Replace `PLAN` below with the reviewed digest. This plan applies only to the selected directory, target and draft.

```sh
python3 -B scripts/write_card.py --library "$CARDS" \
  --file endpoint.md --draft examples/cards/common-time.md --apply PLAN
python3 -B scripts/cards.py --library "$CARDS" --term 'latest start'
python3 -B scripts/cards.py --library "$CARDS" --term 'common time'
python3 -B scripts/cards.py --library "$CARDS" --card endpoint.md
```

For a revision, read the original and prepare the replacement separately. Pass `--replace OLD_SHA256` to both commands, using the digest returned by the latest read. The writer locks the destination directory and rechecks the old file before replacement. Other editors may ignore the lock. Avoid simultaneous changes and use version control or a new filename if you need a complete history.

Directory searches pick up new files automatically. A search limited to indexes sees only listed cards. The writer suggests an index entry relative to the root and leaves all indexes untouched. Confirm the correct relative path before adding it to an index.
