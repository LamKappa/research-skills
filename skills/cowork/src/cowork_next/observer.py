from __future__ import annotations

import os
from pathlib import Path
import platform
import sqlite3
import sys
from typing import Any
from .common import require, loads, dumps, uid, safe_path, digest, bounded_int


class Observer:
    def inspect_state(self, limit: int = 20, *, details: bool = False) -> dict[str, Any]:
        bounded_int(limit, "limit", 1, 200)
        # No writes, no presentation reservation, no read receipts. Same API for CLI/monitor.
        self.db.execute("BEGIN")
        try:
            self.refresh_config()
            team = self.team()
            items = []
            for row in self.db.execute("SELECT id FROM messages WHERE lifecycle!='archived' ORDER BY seq DESC LIMIT ?", (limit,)):
                m = self._msg(row[0], metadata_only=not details, include_summary=True)
                fields = ("id", "seq", "sender", "sender_kind", "kind", "title", "summary", "scopes", "claim", "lifecycle", "created")
                item = {k: m[k] for k in fields}
                if details:
                    item.update({"body": m["body"], "evidence": m["evidence"]})
                recipients = []
                for d in self.db.execute("SELECT * FROM deliveries WHERE message=? ORDER BY agent", (m["id"],)):
                    recipients.append({"agent": d["agent"], "read_at": d["read_at"], "handled_at": d["handled_at"],
                        "disposition": d["disposition"], "handling_note": d["note"], "eligible_checks": d["eligible_checks"],
                        "emissions": d["emissions"], **self.admission(d["agent"], m, d)})
                item["recipients"] = recipients
                item["needs_review"] = bool(self.db.execute("SELECT 1 FROM alerts WHERE target=?", (m["id"],)).fetchone())
                items.append(item)
            requests = []
            for r in self.db.execute("SELECT * FROM requests WHERE state NOT IN('resolved','declined','cancelled') ORDER BY updated"):
                d = dict(r)
                d["waiters"] = [dict(x) for x in self.db.execute("SELECT * FROM request_waiters WHERE request=?", (r["id"],))]
                message = self._msg(r["id"], metadata_only=True)
                d["admission"] = self.admission(r["target"], message)
                d["waiting_seconds"] = max(0, self.now() - message["created"])
                d["cycle"] = bool(self.db.execute("""WITH RECURSIVE r(id) AS (
                    SELECT depends_on FROM request_links WHERE request=? UNION
                    SELECT l.depends_on FROM request_links l JOIN r ON l.request=r.id)
                    SELECT 1 FROM r WHERE id=? LIMIT 1""", (r["id"], r["id"])).fetchone())
                requests.append(d)
            hook = [dict(r) for r in self.db.execute("SELECT * FROM hook_observations ORDER BY session,event")]
            stats = {"messages": self.db.execute("SELECT count(*) FROM messages").fetchone()[0],
                     "emitted_characters": self.db.execute("SELECT COALESCE(sum(char_count),0) FROM batches WHERE status='emitted'").fetchone()[0],
                     "read_receipts": self.db.execute("SELECT count(*) FROM deliveries WHERE read_at IS NOT NULL").fetchone()[0],
                     "last_event": self.db.execute("SELECT COALESCE(max(seq),0) FROM events").fetchone()[0]}
            return {"observer_schema": 1, "root": str(self.root), "config_rev": self.config_rev,
                    "team": team, "messages": items, "open_requests": requests, "hooks": hook, "stats": stats,
                    "semantics": "Activity is not online presence; emitted is not read; handled is not accepted or resolved."}
        finally:
            self.db.rollback()

    def events_since(self, since: int = 0, limit: int = 100) -> dict[str, Any]:
        bounded_int(since, "since", 0, 2**63-1)
        bounded_int(limit, "limit", 1, 1000)
        rows = [dict(r) for r in self.db.execute("SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT ?", (since, limit))]
        for r in rows:
            r["data"] = loads(r["data"])
        return {"observer_schema": 1, "events": rows, "next_since": rows[-1]["seq"] if rows else since,
                "has_more": bool(rows and self.db.execute("SELECT 1 FROM events WHERE seq>? LIMIT 1", (rows[-1]["seq"],)).fetchone())}

    def explain(self, mid: str, aid: str) -> dict[str, Any]:
        self.agent(aid)
        m = self._msg(mid, metadata_only=True)
        d = self.db.execute("SELECT * FROM deliveries WHERE message=? AND agent=?", (mid, aid)).fetchone()
        return {"message": mid, "agent": aid, "stored_delivery": bool(d),
                "route": loads(d["route"]) if d else None,
                "routed_config_rev": d["config_rev"] if d else None,
                "current_config_rev": self.config_rev, "current_work_rev": self._work(aid)["rev"],
                "admission": self.admission(aid, m, d), "not_a_read_receipt": True}

    def doctor(self) -> dict[str, Any]:
        warnings, errors = [], []
        if self.config_drift():
            errors.append("CONFIG_DRIFT: apply the edited project.toml explicitly before writes")
        integrity = self.db.execute("PRAGMA quick_check").fetchone()[0]
        if integrity != "ok":
            errors.append("DATABASE_INTEGRITY: " + integrity)
        if self.db.execute("PRAGMA foreign_key_check").fetchone():
            errors.append("FOREIGN_KEY_VIOLATION")
        journal = self.db.execute("PRAGMA journal_mode").fetchone()[0]
        if journal != "delete":
            errors.append("UNVALIDATED_JOURNAL_MODE: release defaults to DELETE; do not change a live DB without validation")
        missing_goals = []
        for ref in {self.config["project"]["goal_ref"]} | {a["goal_ref"] for a in self.config["agents"]}:
            try:
                safe_path(self.root, ref, must_exist=True)
            except Exception:
                missing_goals.append(ref)
        if missing_goals:
            warnings.append("Goal reference files need confirmation; installer never invents research goals")
        if (self.root / "AGENTS.override.md").exists():
            warnings.append("AGENTS.override.md exists: verify effective instructions manually")
        sessions = []
        for r in self.db.execute("SELECT * FROM sessions ORDER BY id"):
            observed = [dict(x) for x in self.db.execute("SELECT * FROM hook_observations WHERE session=?", (r["id"],))]
            attest = loads(r["probe_confirmed"], {})
            sessions.append({"id": r["id"], "agent": r["agent"], "active": bool(r["active"]),
                             "observed": observed, "user_attestation": attest})
        required = {"tool_context", "goal_continuation", "compaction_recovery"}
        checked = [s for s in sessions if s["active"] and required <= set(s["user_attestation"])]
        supported = len(checked) >= min(2, len(self.config["agents"]))
        if not supported:
            warnings.append("CODEX_CLIENT_UNVERIFIED: two real independent sessions and goal/compaction checks are not yet attested")
        stale = [p["id"] for p in self.team() if p["possibly_stale"]]
        if stale:
            warnings.append("work cards may be stale; absence of updates is not idleness")
        return {"root": str(self.root), "database": str(self.path), "engine_version": __import__('cowork_next').__version__,
                "schema_version": 4, "config_rev": self.config_rev, "integrity": integrity,
                "journal": journal, "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
                "platform": platform.platform(), "errors": errors, "warnings": warnings,
                "missing_goal_refs": missing_goals, "stale_work_cards": stale,
                "sessions": sessions, "adapter_status": "user_attested_in_this_project" if supported else "unverified_degraded",
                "notes": "Attestation is not independent certification; this tool cannot inspect macOS GUI delivery or hidden reasoning."}

    def backup(self) -> dict[str, Any]:
        directory = safe_path(self.root, "cowork/backups")
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (uid("backup") + ".sqlite3")
        destination = sqlite3.connect(path)
        try:
            self.db.backup(destination)
            require(destination.execute("PRAGMA quick_check").fetchone()[0] == "ok", "backup verification failed")
        finally:
            destination.close()
        os.chmod(path, 0o600)
        return {"path": str(path), "sha256": digest(path.read_bytes()),
                "includes_research_files": False, "includes_messages_and_metadata": True}

    def archive(self, days: int = 30, *, apply: bool = False) -> dict[str, Any]:
        bounded_int(days, "days", 1, 3650)
        cutoff = self.now() - days * 86400
        candidates = []
        for r in self.db.execute("SELECT id,created,evidence,claim FROM messages WHERE lifecycle='stored' AND kind NOT IN('request','correction','note')"):
            mid = r["id"]
            if loads(r["evidence"]) or r["claim"] in {"PROVED", "COMPUTATION"}:
                continue
            receipts = self.db.execute("SELECT handled_at FROM deliveries WHERE message=?", (mid,)).fetchall()
            if not receipts or any(x[0] is None for x in receipts) or max(x[0] for x in receipts) > cutoff:
                continue
            linked = any(self.db.execute(sql, (mid,)).fetchone() for sql in [
                "SELECT 1 FROM dependencies WHERE parent=?", "SELECT 1 FROM dependencies WHERE child=?",
                "SELECT 1 FROM usages WHERE message=?", "SELECT 1 FROM hot WHERE message=?",
                "SELECT 1 FROM alerts WHERE target=?", "SELECT 1 FROM alerts WHERE source=?",
                "SELECT 1 FROM messages WHERE parent=?", "SELECT 1 FROM messages WHERE replaces=?",
                "SELECT 1 FROM requests WHERE response_message=?"])
            if not linked:
                candidates.append(mid)
        if not apply:
            return {"preview": True, "candidates": candidates, "policy": "archive visibility only; never delete evidence or idempotency keys"}
        backup = self.backup()
        with self.tx():
            # Re-evaluate after backup under the write transaction; concurrency cannot invalidate protection.
            current = self.archive(days, apply=False)["candidates"]
            for mid in current:
                self.db.execute("UPDATE messages SET lifecycle='archived',archived_at=? WHERE id=?", (self.now(), mid))
            self.event("maintenance.archived", "user", "archive", {"ids": current, "backup": backup["path"]})
            return {"archived": current, "backup": backup, "physical_deletion": False}
