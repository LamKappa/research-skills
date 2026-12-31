# Cowork command reference

Run the project launcher from the installed project root. In these examples `CW` is the script path, `SESSION` is your real hook-reported session ID, and named role IDs come from the [two-person example](../examples/pair.toml). An observer needs no session ID.

```sh
CW=cowork/tools/cowork.py
python3 -B "$CW" --help
python3 -B "$CW" overview --budget 6000
```

Most commands return a JSON envelope with `schema_version`, `release`, `project_id` and `result`. Check the exit status before relying on a response. A retry of the same operation should keep its original `--key`. Reusing a key with different data is rejected.

## Join and describe the current work

```sh
python3 -B "$CW" join --session "$SESSION" --agent author
python3 -B "$CW" team
python3 -B "$CW" checkpoint --session "$SESSION" --expect-rev 0 --file work.json --sync
```

A sample `work.json` for the author's first checkpoint follows.

```json
{"scopes":["meetings"],"needs":["counterexample"],"offers":["interval-proof"],"questions":["common-time"],"summary":"Checking whether one witness can serve all groups."}
```

Use the current work revision for later updates. A stale revision is rejected even for identical content. Repeating unchanged normalized work leaves the revision and update time intact. The optional `--sync` includes the current sync result with the work card.

Use `team --agent author` or `team --scope meetings` to narrow the list. The project owner can explicitly hand off a role with `handoff --agent ID --old-session OLD --new-session NEW --reason REASON` after the hook has observed the new session.

## Share one finding

```sh
python3 -B "$CW" preview-publish --session "$SESSION" --file finding.json
python3 -B "$CW" publish --session "$SESSION" --key witness-01 --file finding.json
python3 -B "$CW" discover --session "$SESSION" --tag counterexample
```

A sample `finding.json` follows. Keep scope names and tags consistent across participants. Cite evidence paths relative to the project when available.

```json
{"title":"A missing common day","body":"A is free Monday and Tuesday, B Tuesday and Wednesday, C Monday and Wednesday. Every pair can meet. The full intersection is empty.","scopes":["meetings"],"tags":["counterexample"],"to":{"reviewer":"Check whether this affects the current proof."}}
```

Preview routing before publishing. For a transferable result, describe the information available at each decision and any change of assumptions. Recheck the recipient's actual model before claiming the same bound there.

## Inspect a message

```sh
python3 -B "$CW" sync --session "$SESSION"
python3 -B "$CW" peek --session "$SESSION" --ids "$MESSAGE"
python3 -B "$CW" open --session "$SESSION" --id "$MESSAGE" --view summary
python3 -B "$CW" open --session "$SESSION" --id "$MESSAGE" --view metadata
python3 -B "$CW" open --session "$SESSION" --id "$MESSAGE" --view evidence
python3 -B "$CW" open --session "$SESSION" --id "$MESSAGE" --offset 0 --limit 8000
```

| View | Content | Read receipt |
| --- | --- | --- |
| `peek` or `summary` | Bounded preview | None |
| `metadata` | Full metadata including assumptions | None |
| `evidence` | Evidence records | None |
| `body`, the default | One body page | After a nonempty page is delivered |
| `full` | Complete message | After successful delivery, even with an empty body |

Use the returned `next_offset` to continue. An output budget can shorten a page. The CLI counts serialized characters, including JSON framing and escaping. A full view that exceeds its budget fails instead of silently dropping evidence. For `team`, `discover`, `hot view` or `uses`, continue with `--cursor` and the same filters. If the version changes, restart from the first page.

```sh
python3 -B "$CW" handle --session "$SESSION" --id "$MESSAGE" \
  --disposition considered --note 'The counterexample requires a gap in availability.'
python3 -B "$CW" reply --session "$SESSION" --key reply-01 --parent "$MESSAGE" \
  --body-file reply.md --depends-on "$SOURCE"
python3 -B "$CW" thread --id "$THREAD"
```

A disposition can be `adopted`, `considered`, `deferred`, `not_relevant` or `incorporated`. Control routine notifications with `thread-subscribe` and `thread-unsubscribe` using `--session` and `--id`. Reading does not subscribe. A thread summary names the last event it covers. Use `summarize-thread --help` for its revision and sequence arguments.

## Requests and answers

A sample `question.json` follows.

```json
{"target":"reviewer","type":"collaboration","request_key":"interval-scope","question":"Does the proof require every group to have continuous availability?","criteria":"Cite the first step that uses continuity or give a counterexample.","blocker":"The draft states the claim for arbitrary sets.","scopes":["meetings"]}
```

Use `clarification` only for a registered object maintained by the recipient. Include its `object` ID. Use `collaboration` to invite new investigation. The following commands belong to different participants. Run each with its own binding and authorization.

```sh
python3 -B "$CW" request --session "$AUTHOR" --key question-01 --file question.json
python3 -B "$CW" request-status --id "$REQUEST"
python3 -B "$CW" open --session "$REVIEWER" --id "$REQUEST"
python3 -B "$CW" respond --session "$REVIEWER" --key answer-01 --id "$REQUEST" \
  --action answer --body-file answer.md
python3 -B "$CW" open --session "$AUTHOR" --id "$ANSWER"
python3 -B "$CW" resolve --session "$AUTHOR" --id "$REQUEST" \
  --reason 'The statement now specifies one closed interval per group.'
```

Each requester independently evaluates the answer and closes their own dependency. `request-status` returns a bounded page of waiters. Continue with `next_cursor`. An updated answer or changed waiting list invalidates earlier cursors.

`respond` accepts `accept`, `answer`, `defer`, `decline` and `need_more`. Provide a reason and `--defer-seconds` for deferral. Use `followup` to add information, `cancel` to end your own wait, and `request-link` to record a dependency between requests. Cycles are reported. They confer no authority to redirect someone else's work.

## Protect a task

Use `focus --agent author --session "$SESSION" --expect-rev 0 --file focus.json` for an initial focus record. Later changes must use its current revision. For a participant, the session and agent must match.

```json
{"mode":"protected","task":"interval-proof","phase":"check endpoints","reason":"Verify boundary cases before accepting the new argument.","scopes":["meetings"],"progress":"Comparing the final two intervals.","review_seconds":900}
```

Choose `open`, `focused` or `protected`. Include `dependencies` for message IDs and `allowed_requests` for specific exceptions. Updating a timer alone cannot renew protected work. The optional `gate` and `batch-run` controls apply only to an explicitly configured experiment path. An ordinary message cannot authorize an experiment.

## Evidence, corrections and advice

```sh
python3 -B "$CW" use --session "$SESSION" --id "$SOURCE" --scope meetings
python3 -B "$CW" uses --agent author --scope meetings
python3 -B "$CW" check --session "$SESSION" --id "$SOURCE"
python3 -B "$CW" unuse --session "$SESSION" --id "$SOURCE" --scope meetings
```

`use` and `unuse` track the current phase. Include a repeatable `--depends-on ID` on replies and answers for durable provenance. `correct` can challenge or withdraw an earlier claim. Use `revise` to publish a replacement. Reserve `check --notify` for authorized corrections. A source whose bytes have changed requires review.

Register a named object with `object` and at least one `--evidence` path. Update a label using its current revision. `hot view` gives the human overview. Supplying a session applies that participant's focus. Only the configured editor should select or remove highlights.

Human suggestions use `note create`, `note revise` or `note withdraw` under the user's authority. Provide a unique key, destination and actual suggestion. A suggestion leaves the recipient's goal unchanged. For exact options consult the individual subcommand's `--help` and the [operations guide](OPERATIONS.md).
