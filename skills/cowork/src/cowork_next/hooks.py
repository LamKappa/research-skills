from __future__ import annotations

import argparse
import json
import shlex
from pathlib import Path
import sys
from typing import TextIO
from .common import CoworkError, require_active, require, ident, dumps, uid
from .engine import Engine
from .participants import HOOK_EVENTS

MAX_INPUT = 1024 * 1024
CONTEXT_EVENTS = {"SessionStart", "PreToolUse", "PostToolUse"}


def output(event: str, context: str, stream: TextIO) -> None:
    stream.write(dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}) + "\n")
    stream.flush()


def handle_hook(root: Path, payload: dict, out: TextIO, err: TextIO, *, fixture: bool = False) -> int:
    """Run only bounded local checks. On failure do not block the underlying research tool."""
    try:
        require(isinstance(payload, dict), "Hook input must be an object")
        event = payload.get("hook_event_name")
        if event not in HOOK_EVENTS:
            return 0
        # Independent main conversations only. Subagent hooks may carry the parent's session id.
        if payload.get("agent_id") or payload.get("agent_type"):
            return 0
        try:
            require_active(root)
        except CoworkError:
            return 0
        session = ident(payload.get("session_id"), "session id", 180)
        cwd = Path(payload.get("cwd", "")).expanduser().resolve()
        root = root.resolve()
        require(cwd == root or cwd.is_relative_to(root), "Hook cwd is outside configured project")
        if cwd != root:
            try:
                require_active(cwd)
            except CoworkError:
                return 0
        with Engine(root, timeout=0.7) as e:
            if not e.config["hooks"]["enabled"]:
                return 0
            source = str(payload.get("source", payload.get("trigger", "")))[:60]
            obs = e.record_hook(session, event, tool=str(payload.get("tool_name", ""))[:120],
                source=source, turn=str(payload.get("turn_id", ""))[:180],
                use=str(payload.get("tool_use_id", ""))[:180], origin="fixture" if fixture else "adapter")
            if not obs["duplicate"] and (event == "PostCompact" or (event == "SessionStart" and source == "compact")):
                with e.tx():
                    e.db.execute("INSERT OR REPLACE INTO maintenance VALUES(?,?)", ("restore-pending:" + session, uid("restore")))
                    e.db.execute("INSERT OR REPLACE INTO maintenance VALUES(?,?)", ("compact-observed:" + session, str(e.now())))
            if event not in CONTEXT_EVENTS:
                return 0
            if obs["duplicate"] and not e.db.execute(
                    "SELECT 1 FROM maintenance WHERE key IN (?,?)",
                    ("presentation-recovery:" + session, "restore-pending:" + session)).fetchone():
                return 0
            # The observation receipt can precede a failed output. An outstanding
            # recovery may retry the same event; prepare() still owns the lease.
            if not obs["bound"]:
                # One hint per unbound session; never claim identity from cwd or from a transcript.
                with e.tx():
                    k = "join-hint:" + session
                    if not e.db.execute("SELECT 1 FROM maintenance WHERE key=?", (k,)).fetchone():
                        command = shlex.join([sys.executable, str(root / "cowork/tools/cowork.py"),
                                              "join", "--session", session, "--agent", "YOUR_ASSIGNED_ID"])
                        msg = (f"Cowork session ID: {session}. If you are an assigned research participant, bind once with "
                               f"{command}. "
                               "Installers and observers must not bind or consume researcher mail. Keep your own /goal.")
                        output(event, msg, out)
                        e.db.execute("INSERT INTO maintenance VALUES(?,?)", (k, "shown"))
                return 0
            state = e.db.execute("SELECT last_recovery FROM sessions WHERE id=?", (session,)).fetchone()
            pending_restore = e.db.execute("SELECT 1 FROM maintenance WHERE key=?", ("restore-pending:" + session,)).fetchone()
            restore = event == "SessionStart" or state[0] == 0 or bool(pending_restore)
            batch = e.prepare(session, restore=restore, source="hook")
            if batch:
                e.emit(batch["id"], lambda s: output(event, s, out))
            # emit() acknowledges only a completely written recovery block.
            # A lease, cancelled batch or failed writer must keep this pending.
        return 0
    except (CoworkError, OSError, ValueError, TypeError, __import__('sqlite3').Error) as exc:
        # No prompts, transcripts, commands or tool results are logged here.
        err.write("cowork hook degraded: " + str(exc).replace("\n", " ")[:280] + "\n")
        err.flush()
        return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Codex lifecycle adapter; JSON on stdin. Never auto-trust hooks.")
    p.add_argument("--root", required=True)
    p.add_argument("--fixture", action="store_true", help="mark replayed events as fixture tests, not client evidence")
    args = p.parse_args(argv)
    try:
        require_active(Path(args.root))
    except CoworkError:
        return 0
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT + 1)
        require(len(raw) <= MAX_INPUT, "Hook input exceeds 1 MiB")
        payload = json.loads(raw)
    except (ValueError, CoworkError) as exc:
        print("cowork hook degraded: malformed or oversized input", file=sys.stderr)
        return 0
    return handle_hook(Path(args.root), payload, sys.stdout, sys.stderr, fixture=args.fixture)


if __name__ == "__main__":
    raise SystemExit(main())
