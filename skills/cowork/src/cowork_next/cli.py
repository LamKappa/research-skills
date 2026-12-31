from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time
from typing import Any
from . import __version__
from .common import CoworkError, dumps, require
from .engine import Engine


def json_input(args) -> dict[str, Any]:
    if getattr(args, "file", None):
        p = Path(args.file)
        require(p.stat().st_size <= 128000, "JSON input exceeds 128 KiB")
        value = json.loads(p.read_text(encoding="utf-8"))
    else:
        raw = getattr(args, "data", None) or "{}"
        require(len(raw.encode()) <= 128000, "JSON input exceeds 128 KiB")
        value = json.loads(raw)
    require(isinstance(value, dict), "input must be a JSON object")
    return value


def body_input(args, field="body") -> str:
    f = getattr(args, field + "_file", None)
    if f:
        p = Path(f)
        require(p.stat().st_size <= 256000, "body file too large")
        return p.read_text(encoding="utf-8")
    return getattr(args, field, "") or ""


def write_json(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2), flush=True)


def parser(default_root: str | None = None):
    p = argparse.ArgumentParser(description="Cowork Next: independent Codex conversations, bounded attention, peer coordination")
    p.add_argument("--root", default=default_root, required=default_root is None, help="actual project root, not the distribution")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    def command(name, session=False, data=False, body=False, key=False):
        q = sub.add_parser(name)
        if session:
            q.add_argument("--session", required=True)
        if key:
            q.add_argument("--key", required=True)
        if data:
            g = q.add_mutually_exclusive_group(required=True)
            g.add_argument("--file")
            g.add_argument("--data", help="JSON object")
        if body:
            g = q.add_mutually_exclusive_group(required=True)
            g.add_argument("--body")
            g.add_argument("--body-file")
        return q
    q = command("init"); q.add_argument("--config")
    command("doctor")
    q = command("team"); q.add_argument("--agent"); q.add_argument("--scope")
    q.add_argument("--view", choices=["summary", "full"], default="summary")
    q.add_argument("--cursor"); q.add_argument("--budget", type=int, default=6000)
    q = command("join", True); q.add_argument("--agent", required=True)
    q = command("handoff"); q.add_argument("--agent", required=True); q.add_argument("--old-session", required=True); q.add_argument("--new-session", required=True); q.add_argument("--reason", required=True)
    q = command("checkpoint", True, True); q.add_argument("--expect-rev", type=int, required=True); q.add_argument("--sync", action="store_true")
    command("publish", True, True, key=True)
    command("preview-publish", True, True)
    command("request", True, True, key=True)
    q = command("request-status"); q.add_argument("--id", required=True); q.add_argument("--limit", type=int, default=20); q.add_argument("--offset", type=int, default=0); q.add_argument("--cursor")
    q = command("respond", True, body=True, key=True); q.add_argument("--id", required=True); q.add_argument("--action", choices=["accept", "answer", "defer", "decline", "need_more"], required=True); q.add_argument("--defer-seconds", type=int, default=0); q.add_argument("--evidence", action="append", default=[])
    q.add_argument("--depends-on", action="append", default=[], help="shared message supporting this answer; repeat for multiple sources")
    for n in ("resolve", "cancel"):
        q = command(n, True); q.add_argument("--id", required=True); q.add_argument("--reason", required=True)
    q = command("followup", True, body=True, key=True); q.add_argument("--id", required=True)
    q = command("request-link", True); q.add_argument("--id", required=True); q.add_argument("--depends-on", required=True)
    q = command("open", True); q.add_argument("--id", required=True); q.add_argument("--offset", type=int, default=0); q.add_argument("--limit", type=int, default=8000)
    q.add_argument("--view", choices=["body", "summary", "metadata", "evidence", "full"], default="body")
    q.add_argument("--budget", type=int, default=10000)
    q = command("peek", True); q.add_argument("--ids", nargs="+", required=True)
    q.add_argument("--offset", type=int, default=0); q.add_argument("--budget", type=int, default=4000)
    q = command("handle", True); q.add_argument("--id", required=True); q.add_argument("--disposition", required=True, choices=["adopted", "considered", "deferred", "not_relevant", "incorporated"]); q.add_argument("--note", required=True)
    q = command("reply", True, body=True, key=True); q.add_argument("--parent", required=True); q.add_argument("--evidence", action="append", default=[])
    q.add_argument("--depends-on", action="append", default=[], help="shared message supporting this reply; repeat for multiple sources")
    q = command("thread"); q.add_argument("--id", required=True)
    for name in ("thread-subscribe", "thread-unsubscribe"):
        q = command(name, True); q.add_argument("--id", required=True)
    q = command("summarize-thread", True, body=True); q.add_argument("--id", required=True); q.add_argument("--expect-rev", type=int, required=True); q.add_argument("--through", type=int, required=True)
    q = command("focus", data=True); q.add_argument("--session"); q.add_argument("--agent", required=True); q.add_argument("--expect-rev", type=int, required=True)
    q = command("discover", True); q.add_argument("--tag", action="append", default=[])
    q.add_argument("--cursor"); q.add_argument("--budget", type=int, default=6000)
    q.add_argument("--view", choices=["summary", "full"], default="summary")
    command("sync", True)
    q = command("correct", True, body=True, key=True); q.add_argument("--id", required=True); q.add_argument("--action", choices=["withdraw", "challenge"], required=True); q.add_argument("--evidence", action="append", default=[])
    q = command("revise", True, data=True, key=True); q.add_argument("--id", required=True)
    q = command("use", True); q.add_argument("--id", required=True); q.add_argument("--scope", required=True)
    q = command("unuse", True); q.add_argument("--id", required=True); q.add_argument("--scope", required=True)
    q = command("uses"); q.add_argument("--agent", required=True); q.add_argument("--scope"); q.add_argument("--cursor"); q.add_argument("--budget", type=int, default=6000)
    q = command("check", True); q.add_argument("--id", required=True); q.add_argument("--notify", action="store_true")
    q = command("object", True); q.add_argument("--id", required=True); q.add_argument("--kind", required=True); q.add_argument("--description", required=True); q.add_argument("--evidence", action="append", required=True)
    q = command("label", True); q.add_argument("--name", required=True); q.add_argument("--object", required=True); q.add_argument("--expect-rev", type=int, required=True)
    q = command("note"); ss = q.add_subparsers(dest="note_action", required=True)
    for n in ("create", "revise"):
        r = ss.add_parser(n); r.add_argument("--key", required=True); r.add_argument("--to", required=True); r.add_argument("--title", required=True)
        b = r.add_mutually_exclusive_group(required=True); b.add_argument("--body"); b.add_argument("--body-file")
        r.add_argument("--scope", action="append", default=[]); r.add_argument("--tag", action="append", default=[])
        if n == "revise": r.add_argument("--id", required=True)
    r = ss.add_parser("withdraw"); r.add_argument("--key", required=True); r.add_argument("--id", required=True); r.add_argument("--reason", required=True)
    q = command("hot"); q.add_argument("action", choices=["view", "select", "remove"]); q.add_argument("--session"); q.add_argument("--id"); q.add_argument("--note", default="")
    q.add_argument("--cursor"); q.add_argument("--budget", type=int, default=6000)
    q.add_argument("--view", choices=["summary", "full"], default="summary")
    q = command("observe"); q.add_argument("--limit", type=int, default=20); q.add_argument("--details", action="store_true"); q.add_argument("--watch", action="store_true"); q.add_argument("--interval", type=float, default=2); q.add_argument("--mode", choices=["events", "dashboard", "jsonl"], default="events")
    q = command("overview"); q.add_argument("--agent"); q.add_argument("--cohort", choices=["native", "legacy", "all"], default="native"); q.add_argument("--budget", type=int, default=6000)
    q = command("events"); q.add_argument("--since", type=int, default=0); q.add_argument("--limit", type=int, default=100)
    q = command("explain-route"); q.add_argument("--id", required=True); q.add_argument("--agent", required=True)
    q = command("queue-status"); q.add_argument("--agent"); q.add_argument("--cursor")
    q.add_argument("--budget", type=int, default=6000)
    q = command("legacy-pending"); q.add_argument("--agent", required=True)
    q.add_argument("--after-seq", type=int, default=0); q.add_argument("--limit", type=int, default=5)
    command("legacy-status")
    q = command("legacy-versions"); q.add_argument("--offset", type=int, default=0); q.add_argument("--limit", type=int, default=20)
    q = command("legacy-evidence"); q.add_argument("--sha256", required=True)
    q = command("legacy-impact"); q.add_argument("--id", required=True)
    q.add_argument("--offset", type=int, default=0); q.add_argument("--limit", type=int, default=20)
    q = command("legacy-row"); q.add_argument("--table", required=True); q.add_argument("--key", required=True)
    q = command("legacy-ack", True); q.add_argument("--id", required=True)
    q.add_argument("--disposition", choices=["handled", "irrelevant"], default="handled"); q.add_argument("--note", default="")
    q = command("legacy-supersede", True, True, key=True); q.add_argument("--id", required=True)
    command("backup")
    q = command("archive"); q.add_argument("--days", type=int, default=30); q.add_argument("--apply", action="store_true")
    q = command("config"); q.add_argument("action", choices=["preview", "apply"]); q.add_argument("--expect-rev", type=int)
    q = command("probe"); q.add_argument("action", choices=["status", "arm", "confirm"]); q.add_argument("--session"); q.add_argument("--token"); q.add_argument("--client"); q.add_argument("--check", action="append", default=[])
    command("gate", True)
    q = command("batch-run", True); q.add_argument("command", nargs=argparse.REMAINDER)
    return p


def watch(root: Path, args) -> int:
    import math
    require(math.isfinite(args.interval) and 0.2 <= args.interval <= 3600, "interval must be 0.2..3600")
    mode = args.mode
    if mode == "dashboard" and not sys.stdout.isatty():
        mode = "events"
    seq = 0
    first = True
    file_identity = None
    old_term = signal.getsignal(signal.SIGTERM)
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        last_error = None
        last_error_at = 0.0
        while True:
            try:
                with Engine(root, readonly=True) as e:
                    stat = e.path.stat()
                    identity = (stat.st_dev, stat.st_ino)
                    maximum = e.db.execute("SELECT COALESCE(max(seq),0) FROM events").fetchone()[0]
                    reset = file_identity is not None and (identity != file_identity or maximum < seq)
                    if reset:
                        first = True
                    file_identity = identity
                    if first or mode == "dashboard":
                        snapshot = e.inspect_state(args.limit, details=args.details)
                        if mode == "dashboard":
                            sys.stdout.write("\033[2J\033[H")
                        snapshot["observer_reset"] = reset
                        if mode == "jsonl": print(dumps(e.envelope(snapshot)), flush=True)
                        else: write_json(e.envelope(snapshot))
                        seq = snapshot["stats"]["last_event"] if first else seq
                        first = False
                    else:
                        batch = e.events_since(seq, 1000)
                        for item in batch["events"]:
                            if args.details and item["kind"] == "message.stored":
                                m = e._msg(item["entity"])
                                item["message"] = {k: m[k] for k in ("title", "summary", "body", "sender", "kind")}
                            if mode == "jsonl": print(dumps(e.envelope(item)), flush=True)
                            else: write_json(e.envelope(item))
                        seq = batch["next_since"]
                        if batch["has_more"]:
                            continue
                last_error = None
            except (sqlite3.OperationalError, OSError) as exc:
                message = type(exc).__name__ + ": " + str(exc).replace("\n", " ")[:240]
                now = time.monotonic()
                if message != last_error or now - last_error_at >= 30:
                    print(dumps({"observer_error": message, "retrying": True, "writes_state": False}), file=sys.stderr, flush=True)
                    last_error_at = now
                last_error = message
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 0
    finally:
        signal.signal(signal.SIGTERM, old_term)


def main(argv=None, *, default_root: str | None = None) -> int:
    args = parser(default_root).parse_args(argv)
    root = Path(args.root).expanduser().resolve()
    try:
        from .common import require_active
        require_active(root)
        if args.cmd == "init":
            config = Path(args.config) if args.config else root / "cowork/project.toml"
            raw = config.read_text(encoding="utf-8")
            require(config.resolve() == (root / "cowork/project.toml").resolve(), "install or copy the reviewed config into cowork/project.toml first")
            write_json(Engine.initialize(root, raw)); return 0
        if args.cmd == "observe" and args.watch:
            return watch(root, args)
        readonly = args.cmd in {"doctor", "team", "observe", "overview", "uses", "events", "explain-route", "thread", "discover", "gate", "backup", "request-status", "peek", "preview-publish", "queue-status", "legacy-pending", "legacy-status", "legacy-versions", "legacy-evidence", "legacy-impact", "legacy-row"} or (args.cmd == "open" and args.view in {"summary", "metadata", "evidence"}) or (args.cmd == "hot" and args.action == "view") or (args.cmd == "probe" and args.action == "status") or (args.cmd == "config" and args.action == "preview") or (args.cmd == "archive" and not args.apply)
        with Engine(root, readonly=readonly) as e:
            c = args.cmd
            if c == "doctor": result = e.doctor()
            elif c == "team": result = e.team_page(agent=args.agent, scope=args.scope, view=args.view, cursor=args.cursor, budget=args.budget)
            elif c == "join": result = e.join(args.session, args.agent)
            elif c == "handoff": result = e.handoff(args.agent, args.old_session, args.new_session, args.reason)
            elif c == "checkpoint":
                result = e.checkpoint(args.session, args.expect_rev, json_input(args))
                if args.sync:
                    batch = e.prepare(args.session, explicit=True, source="checkpoint")
                    emitted = batch and e.emit(batch["id"], lambda text: write_json(
                        e.envelope({**result, "sync": {"text": text, "batch": batch["id"]}})))
                    if not emitted:
                        write_json(e.envelope({**result, "sync": {"text": "", "batch": None}}))
                else:
                    write_json(e.envelope(result))
                return 0
            elif c == "publish": result = e.publish(args.session, args.key, json_input(args))
            elif c == "preview-publish": result = e.preview_publish(args.session, json_input(args))
            elif c == "request": result = e.request(args.session, args.key, json_input(args))
            elif c == "request-status": result = e.request_status(args.id, limit=args.limit, offset=args.offset, cursor=args.cursor)
            elif c == "respond": result = e.respond(args.session, args.key, args.id, args.action, body_input(args), args.defer_seconds, args.evidence, depends_on=args.depends_on)
            elif c == "resolve": result = e.resolve(args.session, args.id, args.reason)
            elif c == "cancel": result = e.cancel_request(args.session, args.id, args.reason)
            elif c == "followup": result = e.followup(args.session, args.key, args.id, body_input(args))
            elif c == "request-link": result = e.request_link(args.session, args.id, args.depends_on)
            elif c == "open":
                e.open_message(args.session, args.id, args.offset, args.limit,
                               view=args.view, budget=args.budget,
                               writer=lambda value: write_json(e.envelope(value)))
                return 0
            elif c == "peek": result = e.peek_messages(args.session, args.ids, offset=args.offset, budget=args.budget)
            elif c == "handle": result = e.handle(args.session, args.id, args.disposition, args.note)
            elif c == "reply": result = e.reply(args.session, args.key, args.parent, body_input(args), args.evidence, depends_on=args.depends_on)
            elif c in {"thread-subscribe", "thread-unsubscribe"}:
                result = e.thread_subscription(args.session, args.id, subscribed=c == "thread-subscribe")
            elif c == "thread":
                r = e.db.execute("SELECT * FROM threads WHERE id=?", (args.id,)).fetchone()
                require(r is not None, "unknown thread")
                result = dict(r)
                result["after_summary"] = [dict(x) for x in e.db.execute("SELECT id,seq,kind,lifecycle FROM messages WHERE thread=? AND seq>? ORDER BY seq LIMIT 100", (args.id, r["summary_through"]))]
                result["summary_is_external_content_not_goal"] = True
            elif c == "summarize-thread": result = e.thread_summary(args.session, args.id, args.expect_rev, args.through, body_input(args))
            elif c == "focus": result = e.set_focus(args.agent, args.expect_rev, json_input(args), session=args.session)
            elif c == "discover": result = e.discover_page(args.session, args.tag, view=args.view, cursor=args.cursor, budget=args.budget)
            elif c == "sync":
                batch = e.prepare(args.session, explicit=True, source="sync")
                emitted = batch and e.emit(batch["id"], lambda text: write_json(e.envelope({"batch": batch["id"], "text": text})))
                if not emitted: write_json(e.envelope({"text": "", "batch": None}))
                return 0
            elif c == "correct": result = e.correct(args.session, args.key, args.id, args.action, body_input(args), args.evidence)
            elif c == "revise": result = e.revise(args.session, args.key, args.id, json_input(args))
            elif c == "use": result = e.use(args.session, args.id, args.scope)
            elif c == "unuse": result = e.unuse(args.session, args.id, args.scope)
            elif c == "uses": result = e.usage_page(agent=args.agent, scope=args.scope, cursor=args.cursor, budget=args.budget)
            elif c == "check": result = e.check_provenance(args.session, args.id, notify=args.notify)
            elif c == "object": result = e.register_object(args.session, args.id, args.kind, args.description, args.evidence)
            elif c == "label": result = e.set_label(args.session, args.name, args.object, args.expect_rev)
            elif c == "note":
                if args.note_action == "withdraw": result = e.correct(None, args.key, args.id, "withdraw", args.reason)
                else:
                    to = {a.strip(): "explicit user reference advice" for a in args.to.split(",") if a.strip()}
                    data = {"title": args.title, "body": body_input(args), "to": to, "scopes": args.scope, "tags": args.tag}
                    result = e.note(args.key, data, replaces=args.id if args.note_action == "revise" else None)
            elif c == "hot":
                if args.action == "view": result = e.hot_page(args.session, view=args.view, cursor=args.cursor, budget=args.budget)
                elif args.action == "select": result = e.hot_select(args.session, args.id, args.note)
                else: result = e.hot_remove(args.session, args.id)
            elif c == "observe": result = e.inspect_state(args.limit, details=args.details)
            elif c == "overview": result = e.overview(agent=args.agent, cohort=args.cohort, budget=args.budget)
            elif c == "events": result = e.events_since(args.since, args.limit)
            elif c == "explain-route": result = e.explain(args.id, args.agent)
            elif c == "queue-status": result = e.queue_page(agent=args.agent, cursor=args.cursor, budget=args.budget)
            elif c == "legacy-pending": result = e.legacy_pending(args.agent, args.after_seq, args.limit)
            elif c == "legacy-status": result = e.legacy_status()
            elif c == "legacy-versions": result = e.legacy_versions(offset=args.offset, limit=args.limit)
            elif c == "legacy-evidence": result = e.legacy_evidence(args.sha256)
            elif c == "legacy-impact": result = e.legacy_impact(args.id, args.offset, args.limit)
            elif c == "legacy-row": result = e.legacy_row(args.table, args.key)
            elif c == "legacy-ack": result = e.legacy_ack(args.session, args.id, args.disposition, args.note)
            elif c == "legacy-supersede": result = e.legacy_supersede(args.session, args.key, args.id, json_input(args))
            elif c == "backup": result = e.backup()
            elif c == "archive": result = e.archive(args.days, apply=args.apply)
            elif c == "config":
                raw = (root / "cowork/project.toml").read_text(encoding="utf-8")
                result = e.preview_config(raw) if args.action == "preview" else e.apply_config(raw, args.expect_rev)
            elif c == "probe":
                if args.action == "status": result = e.doctor()
                elif args.action == "arm": result = e.arm_probe(args.session)
                else: result = e.confirm_probe(args.session, args.token, args.client, args.check)
            elif c == "gate": result = e.gate(args.session)
            elif c == "batch-run":
                result = e.gate(args.session)
                if not result["allowed"]:
                    write_json(e.envelope(result)); return 3
                command = args.command[1:] if args.command[:1] == ["--"] else args.command
                require(command, "provide an explicit executable after --")
                e.close()
                completed = subprocess.run(command, cwd=root, check=False)
                return completed.returncode
            else: raise CoworkError("unsupported command")
            write_json(e.envelope(result))
            return 2 if c == "doctor" and result["errors"] else 0
    except (CoworkError, OSError, ValueError, TypeError, sqlite3.Error) as exc:
        write_json({"ok": False, "error": str(exc), "root": str(root), "release": __version__})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
