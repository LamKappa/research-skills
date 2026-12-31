# Search, retrieval and evidence

Run the commands from the skill directory. Search records contain the query and time. Keep them outside shared repositories. The example creates a disposable output directory and prints its path. For a lasting record, choose a new private directory and set `OUT` to it. To resume later, restore that same variable and return to the skill directory.

## Try the snippet ranker offline

```sh
python3 -B scripts/triage_markdown.py examples/catalog.md \
  --require 'pairwise intersection' --prefer 'closed intervals' --caution 'arbitrary'
```

Expect two results. Row 7 covers intervals. Row 8 covers general sets and remains visible despite the caution flag. Requiring both `closed intervals` and `arbitrary` with two `--require` options should give zero results. The phrases belong to different rows.

## Search public repositories

```sh
OUT="$(mktemp -d "${TMPDIR:-/tmp}/repo-search.XXXXXXXX")" || exit 1
printf '%s\n' "$OUT"
python3 -B scripts/search_repositories.py '"pairwise intersection" in:readme' \
  --pages 2 > "$OUT/search.json"
```

[Repository search](https://docs.github.com/en/search-github/searching-on-github/searching-for-repositories) can target README text. Try a separate query such as `"Helly property" in:readme` or a second ranking with `--sort updated`. For nested documents, [web code search](https://docs.github.com/en/search-github/github-code-search/understanding-github-code-search-syntax) accepts queries such as `content:"pairwise intersection" path:*.md`. Record the search surfaces separately.

The [search script](../scripts/search_repositories.py) limits results to public repositories and defaults to anonymous requests. Use `--use-env-auth` only with existing authorization. It reads the existing token from the environment and blocks redirects.

`query_pages_exhausted` describes the observed page chain. For exit code 2, inspect `status`, `flags` and any returned pages. [REST search](https://docs.github.com/en/rest/search/search) exposes at most 1,000 results per query. If needed, split broad searches into disjoint creation-date ranges and document gaps. Respect rate limits and server retry times.

## Retrieve a selection

Look at the saved list before choosing candidates. This example fetches the first one.

```sh
python3 -B scripts/fetch_readmes.py "$OUT/search.json" "$OUT/papers" --candidate 1
```

Repeat `--candidate` for other one-based list positions. `observed_rank` is the original position before deduplication. Without a selection, the script attempts five repositories per batch by default, at most twelve.

The [retriever](../scripts/fetch_readmes.py) uses file locking on macOS or Linux. It checks repository identity, public visibility and the current default branch commit before downloading the README anonymously. Use a new directory for the first batch. To continue, specify `--resume` with the same audit and destination. Existing evidence is checked before reuse. An optional `--cache` must point to a separate trusted directory. It can reuse identical commits but still checks current repository visibility and identity.

Use `triage_order` in `manifest.json` to map downloaded files to their candidates. A failed download can shift input positions. If the first README was fetched, try this command.

```sh
python3 -B scripts/triage_markdown.py "$OUT/papers/0001.md" --require 'intersection'
```

In the output, `file` indexes this invocation's input list. Multiple required terms must all match. Preference and caution terms affect ranking only. Each file is limited to 2 MB. Exit code 2 indicates a skipped or unreadable input. Before citing any excerpt, open the actual passage. Resolve relative links against the original README path at the same commit and reject paths outside the repository.
