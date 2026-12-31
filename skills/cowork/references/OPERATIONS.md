# Operations, backup and recovery

## Inspect local state

Run from the installed project root.

```sh
CW=cowork/tools/cowork.py
python3 -B "$CW" doctor
python3 -B "$CW" overview --budget 6000
python3 -B "$CW" queue-status
python3 -B "$CW" observe
python3 -B "$CW" explain-route --id "$MESSAGE" --agent "$AGENT"
```

For a count or status question start with `overview`. It returns aggregate counts and a limited sample of open requests. Use `request-status` for an individual request. Select `--cohort legacy` or `--cohort all` explicitly when needed. A sample can omit records included in the totals.

See the [read-only viewer](WATCH.md) for the terminal dashboard. `observe --details` includes message bodies and can expose unpublished research. Use it only when the summary leaves a specific question open. Observer commands leave participants' read receipts, focus and sync state unchanged.

## Change configuration

The editable configuration lives in `cowork/project.toml`. The database records what was applied and its revision. The project owner can preview changes and then apply the approved configuration.

```sh
python3 -B "$CW" config preview
python3 -B "$CW" config apply --expect-rev "$REVISION"
```

Write operations refuse unapproved configuration drift. Active dependencies can prevent disabling a module. The `agents[].collaborators` field is optional. Omitting it leaves normal routing in place. An empty list blocks new ordinary collaboration for that role. Explicit constraints on both sides apply.

Routine reminders default to a minimum interval of 120 seconds when unread and 600 after reading. The corresponding settings are `ordinary_unread_reminder_seconds` and `ordinary_read_reminder_seconds`. The latter must be at least the former. New messages have separate eligibility.

`action_reserve_chars` leaves part of the existing context budget available for actionable changes. It defaults to 1,200 characters and preserves at least 600 for other delivery. Critical corrections have a separate budget. Budgeting changes presentation, not the stored history.

## Preserve data

Use `python3 -B "$CW" backup` to create a SQLite backup and check its integrity. It covers collaboration records and metadata. Back up the actual project files separately. Keep active databases out of multi-machine sync folders. Preserve the configured journal mode.

```sh
python3 -B "$CW" archive --days 30
python3 -B "$CW" archive --days 30 --apply
```

Inspect the preview before applying the archive operation. Archiving changes the active view. Preserve proof files, historical dependencies and idempotency records.

## Recover an offline project

First stop the project's writers through their normal controls and retain the source files. Use a trusted backup for the same project identity, root, schema and configuration. Preview the restoration before approving any replacement. Keep the owner's pause marker in force if present. The tool will decline access to a paused project.

```sh
RESTORE=.agents/skills/cowork/scripts/restore_backup.py
python3 -B "$RESTORE" --root . --backup "$BACKUP"
python3 -B "$RESTORE" --root . --backup "$BACKUP" --apply --sessions-paused
```

The `--sessions-paused` flag is the operator's confirmation that writers have stopped. It does not stop them. Never restore a database into a different active project. Use `doctor` and the read-only overview after recovery.

## Existing migrated histories

Fresh projects do not create legacy tables. Compatibility commands recognize completed `v3-migration-1` data only. `legacy-status`, `legacy-pending`, `legacy-versions`, `legacy-impact` and `legacy-row` provide bounded inspection. An incomplete migration or active migration fence blocks normal writes. This version supplies no importer or live database upgrade. Preserve the existing installation and consult its own recovery procedure.
