# Read-only terminal viewer

Run from the installed project.

```sh
python3 -B cowork/tools/cowork_watch.py
```

Choose `1` for the overview, `2` for messages and notes, `3` for requests or `4` for people. Use the arrow keys or `j` and `k` to move, Enter for details, Esc to return, `r` to refresh and `q` to quit the viewer. Closing it leaves project sessions running.

```sh
python3 -B cowork/tools/cowork_watch.py --once --view requests
python3 -B cowork/tools/cowork_watch.py --mode events
python3 -B cowork/tools/cowork_watch.py --message MESSAGE_ID
python3 -B cowork/tools/cowork_watch.py --agent author --agent reviewer
```

The viewer polls every two seconds by default. Its recent window includes up to `--limit` unarchived messages, between 1 and 200. The project counts can be larger. Body text is requested only with `--details` or `--message`. Treat saved output as potentially private research data.

The viewer uses the read-only observation and event interfaces. It leaves agent identity, read receipts, focus and cursors unchanged. A stale snapshot is labeled after an error. A closed wait may mean confirmation or cancellation. An empty needs list means no current needs, while a missing list means the participant supplied no information.

Use `--snapshot observe.json --once` for a previously saved observation. The observer checks the schema and project identity. A hook event shows that an integration ran. No online presence, understanding or proof status follows from the event alone.
