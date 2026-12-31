# Bring your own Markdown library

Choose a directory containing cards you can read. One UTF-8 Markdown file per card is enough. Filenames, subdirectories and headings are up to you. A title, assumptions, an operation, a failure case and an evidence note make a good starting point.

From the skill directory, replace `CARDS` with your library path. Repeated terms are combined as a union and ranked by the number of distinct matches. The search normalizes Unicode, case and whitespace. Try synonyms separately.

```sh
CARDS='examples/cards'
python3 -B scripts/cards.py --library "$CARDS" --term 'common time' --limit 5
python3 -B scripts/cards.py --library "$CARDS" --card pairwise.md
```

Add `--expect-sha256` and the digest from the search to require the same version on opening. Search again if the file changed. The reader creates no index and follows no links embedded in cards. Directory mode considers all visible Markdown files under the selected root. Use explicit indexes to narrow the scope in a mixed collection.

## Optional indexes

Index filenames are arbitrary. Allow one Markdown list item per line, plus blank lines and headings. Resolve targets relative to the index's directory and keep them inside the library. For two cards next to an index, the index might contain the following.

```md
# Available methods

- [Construction](common-time.md)
- [Failure case](pairwise.md)
```

Include `--index index.md` when searching and when opening a card, using the actual library-relative index path. Repeat it to search a union of indexes. Only direct targets are opened. Results for one index cover that index alone.

Hidden items are excluded and links in the directory tree are skipped. Each file is limited to 256 KiB. The reader processes at most 32 MiB of cards and inspects up to 4,096 directory entries per run. `more` indicates additional matches. `complete` reports coverage of the selected scope under these rules. On exit code 2 inspect the error or `reasons` before drawing a conclusion.
