# From a search result to a reusable argument

[Research Skills](README.md) · [中文说明](README.zh-CN.md)

This walkthrough uses the meeting-time example from the homepage. Run each command at the repository root. The first three steps only read the bundled examples. The final step creates a temporary notebook if you choose to save your work.

## 1. Separate two similar claims

```sh
python3 -B skills/github-search/scripts/triage_markdown.py \
  skills/github-search/examples/catalog.md --require 'pairwise intersection' --prefer 'closed intervals'
```

The results point to two different table rows. The [endpoint argument](skills/github-search/examples/closed-intervals.md) assumes intervals. The [three-day example](skills/github-search/examples/sets.md) allows arbitrary sets. Combining the conclusion of one row with the assumptions of the other would produce a false claim.

## 2. Check the attempted proof

```sh
python3 -B skills/research-route-review/scripts/check_route.py \
  --project-root skills/research-route-review/examples --plan 'handoff.md#sets'
python3 -B skills/research-route-review/scripts/check_route.py \
  --project-root skills/research-route-review/examples --plan 'handoff.md#intervals'
```

The first report recommends dropping the pairwise rule for general sets. The second points to the construction for a restricted class. Open the [evidence](skills/research-route-review/examples/evidence.md) and check the inference. A structurally valid checkpoint can still contain a mathematical mistake.

## 3. Find the method without knowing its name

```sh
python3 -B skills/method-cards/scripts/cards.py --demo --term 'common time'
python3 -B skills/method-cards/scripts/cards.py --demo --card common-time.md
```

Try another phrase, such as `latest start`. A useful card should say when the method applies, how to use it and which example would rule out a broader claim. To keep your own cards, start with the [save and revision guide](skills/method-cards/references/save.md).

## 4. Save just the evidence you need

```sh
WORK="$(mktemp -d)"
ARCHIVE=skills/research-archive/scripts/archive.py
DRAFT=skills/research-archive/examples/sets.json
python3 -B "$ARCHIVE" --db "$WORK/notes.sqlite" init
python3 -B "$ARCHIVE" --db "$WORK/notes.sqlite" add "$DRAFT"
```

The preview includes the evidence name and its digest. Review the scope and replace `PLAN` with the returned plan digest. The same preview cannot authorize changed evidence.

```sh
python3 -B "$ARCHIVE" --db "$WORK/notes.sqlite" add "$DRAFT" --apply PLAN
python3 -B "$ARCHIVE" --db "$WORK/notes.sqlite" resume --topic meetings
python3 -B "$ARCHIVE" --db "$WORK/notes.sqlite" restore meeting-01 --out "$WORK/restored"
```

Compare `days.txt` in the restored folder with the [original evidence](skills/research-archive/examples/days.txt). To keep an argument and its relative links usable later, include all referenced files in the record. The [archive guide](skills/research-archive/references/records.md) explains corrections, reviews and exchanging a single entry.
