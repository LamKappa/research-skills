from __future__ import annotations

from typing import Any
from .common import require, ident, text, tokens, dumps, loads, digest, rowdict, bounded_int
from .config import parse_config, LIMITS

HOOK_EVENTS = {"SessionStart", "PreToolUse", "PostToolUse", "PostCompact", "Stop", "SessionEnd"}


class Participants:
    def record_hook(self, session: str, event: str, *, tool: str = "", source: str = "",
                    turn: str = "", use: str = "", origin: str = "adapter") -> dict[str, Any]:
        ident(session, "session", 180)
        require(event in HOOK_EVENTS, "unsupported hook event")
        require(origin in {"adapter", "fixture"}, "invalid hook provenance")
        tool = text(tool, "tool", 120, empty=True)
        with self.tx():
            self.db.execute("INSERT OR IGNORE INTO sessions(id,created) VALUES(?,?)", (session, self.now()))
            # Use documented call ids when present. No transcript contents are retained.
            receipt = digest([session, event, turn, use, source, origin]) if (use and event in {"PreToolUse", "PostToolUse"}) else ""
            if receipt and self.db.execute("SELECT 1 FROM hook_receipts WHERE key=?", (receipt,)).fetchone():
                return {"duplicate": True, "bound": bool(self.db.execute(
                    "SELECT active FROM sessions WHERE id=?", (session,)).fetchone()[0])}
            if receipt:
                self.db.execute("INSERT INTO hook_receipts VALUES(?,?)", (receipt, self.now()))
            self.db.execute("""INSERT INTO hook_observations VALUES(?,?,?,1,?,?)
                ON CONFLICT(session,event,origin) DO UPDATE SET count=count+1,last_at=excluded.last_at,tool=excluded.tool""",
                            (session, event, origin, self.now(), tool))
            row = self.db.execute("SELECT * FROM sessions WHERE id=?", (session,)).fetchone()
            return {"duplicate": False, "bound": bool(row["active"] and row["agent"]),
                    "agent": row["agent"], "source": source}

    def join(self, session: str, agent: str) -> dict[str, Any]:
        ident(session, "session", 180)
        with self.tx():
            self.agent(agent)
            r = self.db.execute("SELECT * FROM sessions WHERE id=?", (session,)).fetchone()
            require(r is not None, "session not observed by Hook; use probe to inspect actual session id")
            require(r["agent"] in (None, agent), "session already belongs to another identity")
            live = self.db.execute("SELECT id FROM sessions WHERE agent=? AND active=1", (agent,)).fetchone()
            require(live is None or live[0] == session, "agent already bound; explicit user handoff required")
            if not (r["active"] and r["agent"] == agent):
                self.db.execute("UPDATE sessions SET agent=?,active=1 WHERE id=?", (agent, session))
                self.event("session.joined", agent, session, {})
            return {"agent": agent, "session": session, "root": str(self.root)}

    def handoff(self, agent: str, old_session: str, new_session: str, reason: str) -> dict[str, Any]:
        reason = text(reason, "handoff reason", 800)
        with self.tx():
            self.agent(agent)
            require(self.actor(old_session) == agent, "old binding changed")
            row = self.db.execute("SELECT * FROM sessions WHERE id=?", (new_session,)).fetchone()
            require(row is not None and not row["active"] and row["agent"] in (None, agent),
                    "new session must be an observed, unbound session")
            self.db.execute("UPDATE sessions SET active=0 WHERE id=?", (old_session,))
            self.db.execute("UPDATE sessions SET agent=?,active=1 WHERE id=?", (agent, new_session))
            self.event("session.handoff", "user", agent, {"from": old_session, "to": new_session, "reason": reason})
            return {"agent": agent, "session": new_session}

    def checkpoint(self, session: str, expected_rev: int, data: dict[str, Any]) -> dict[str, Any]:
        require(set(data) <= {"scopes", "needs", "offers", "questions", "summary"}, "unknown checkpoint field")
        with self.tx():
            aid = self.actor(session)
            old = self.db.execute("SELECT * FROM work WHERE agent=?", (aid,)).fetchone()
            require(type(expected_rev) is int and old["rev"] == expected_rev, "stale checkpoint revision")
            updated = loads(old["data"])
            for k, v in data.items():
                updated[k] = text(v, "summary", 1200, empty=True) if k == "summary" else tokens(v, k)
            if updated == loads(old["data"]):
                return {"agent": aid, "rev": old["rev"], "work": updated, "changed": False}
            self.db.execute("UPDATE work SET rev=rev+1,data=?,updated=? WHERE agent=?",
                            (dumps(updated), self.now(), aid))
            self.event("work.updated", aid, aid, {"rev": expected_rev + 1, "scopes": updated["scopes"]})
            return {"agent": aid, "rev": expected_rev + 1, "work": updated, "changed": True}

    def team(self) -> list[dict[str, Any]]:
        result = []
        for r in self.db.execute("SELECT a.*,w.rev,w.data,w.updated FROM agents a JOIN work w ON w.agent=a.id WHERE a.active=1 ORDER BY a.id"):
            d = dict(r)
            d["work"] = loads(d.pop("data"))
            d["possibly_stale"] = self.now() - d["updated"] > self.policy["work_stale_seconds"]
            f = self.db.execute("SELECT * FROM focus WHERE agent=?", (d["id"],)).fetchone()
            d["focus"] = dict(f) if f else None
            if f and f["mode"] != "open" and f["review_at"] < self.now():
                d["focus"]["effective_mode"] = "stale_protected" if f["mode"] == "protected" else "stale_focused"
            result.append(d)
        return result

    def set_focus(self, agent: str, expected_rev: int, data: dict[str, Any], *, session: str | None = None) -> dict[str, Any]:
        allowed = {"mode", "task", "phase", "scopes", "dependencies", "allowed_requests", "reason", "progress", "review_seconds"}
        require(set(data) <= allowed, "unknown focus field")
        with self.tx():
            self.enabled("focus")
            self.agent(agent)
            actor = self.actor(session) if session else "user"
            require(actor in {agent, "user"}, "cannot change another agent's focus")
            old = self.db.execute("SELECT * FROM focus WHERE agent=?", (agent,)).fetchone()
            rev = old["rev"] if old else 0
            require(expected_rev == rev, "stale focus revision")
            mode = data.get("mode", "open")
            require(mode in {"open", "focused", "protected"}, "invalid focus mode")
            task = ident(data.get("task", "none"), "focus task")
            phase = text(data.get("phase", ""), "phase", 240, empty=(mode == "open"))
            reason = text(data.get("reason", ""), "focus reason", 800)
            progress = text(data.get("progress", ""), "progress", 800, empty=(old is None))
            scopes = tokens(data.get("scopes", []), "focus scopes")
            deps = tokens(data.get("dependencies", []), "focus dependencies")
            permitted = tokens(data.get("allowed_requests", []), "allowed requests")
            require(mode == "open" or (task != "none" and scopes), "protected/focused work needs a concrete task and scopes")
            for mid in deps:
                require(self.db.execute("SELECT 1 FROM messages WHERE id=?", (mid,)).fetchone(), "unknown focus dependency")
            for rid in permitted:
                r = self.db.execute("SELECT target FROM requests WHERE id=?", (rid,)).fetchone()
                require(r is not None and r[0] == agent, "allowed request is not addressed to this agent")
            if old and mode != "open" and old["mode"] != "open":
                require((task, phase, progress) != (old["task"], old["phase"], old["progress"]),
                        "cannot renew focus by only refreshing its timestamp")
            seconds = bounded_int(data.get("review_seconds", self.policy["focus_review_seconds"]), "review_seconds", *LIMITS["focus_review_seconds"])
            vals = (agent, rev + 1, mode, task, phase, dumps(scopes), dumps(deps), dumps(permitted), reason,
                    progress, actor, self.now(), self.now() + seconds)
            self.db.execute("INSERT OR REPLACE INTO focus VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", vals)
            self.event("focus.changed", actor, agent, {"rev": rev + 1, "mode": mode, "task": task})
            return {"agent": agent, "rev": rev + 1, "mode": mode}

    def preview_config(self, raw: str) -> dict[str, Any]:
        new = parse_config(raw)
        old_agents = {a["id"] for a in self.config["agents"]}
        new_agents = {a["id"] for a in new["agents"]}
        blocked = []
        for aid in old_agents - new_agents:
            if self.db.execute("SELECT 1 FROM sessions WHERE agent=? AND active=1", (aid,)).fetchone():
                blocked.append(f"agent {aid} has an active binding")
            if self.db.execute("SELECT 1 FROM deliveries WHERE agent=? AND handled_at IS NULL", (aid,)).fetchone():
                blocked.append(f"agent {aid} has unhandled deliveries")
        for m in self.config["modules"]:
            if self.config["modules"][m] and not new["modules"][m]:
                if m == "focus" and self.db.execute("SELECT 1 FROM focus WHERE mode!='open'").fetchone():
                    blocked.append("finish protected focus before disabling focus")
                if m == "requests" and self.db.execute("SELECT 1 FROM requests WHERE state NOT IN('resolved','declined','cancelled')").fetchone():
                    blocked.append("active requests depend on requests module")
                if m == "knowledge" and self.db.execute("SELECT 1 FROM dependencies UNION SELECT 1 FROM alerts LIMIT 1").fetchone():
                    blocked.append("registered dependencies/alerts still require knowledge module")
        return {"expected_rev": self.config_rev, "new_hash": digest(raw.encode()), "blocked": blocked,
                "added_agents": sorted(new_agents - old_agents), "removed_agents": sorted(old_agents - new_agents),
                "normalized": new}

    def apply_config(self, raw: str, expected_rev: int) -> dict[str, Any]:
        with self.tx(allow_config_drift=True):
            require(expected_rev == self.config_rev, "stale config revision")
            preview = self.preview_config(raw)
            require(not preview["blocked"], "; ".join(preview["blocked"]))
            require(digest((self.root / "cowork/project.toml").read_bytes()) == digest(raw.encode()),
                    "edit cowork/project.toml first; apply commits that exact intent file")
            cfg = preview["normalized"]
            if self.config_hash == preview["new_hash"]:
                return {"rev": self.config_rev, "changed": False}
            rev = self.config_rev + 1
            self.db.execute("INSERT INTO configs VALUES(?,?,?,?,?)", (rev, raw, preview["new_hash"], dumps(cfg), self.now()))
            self.db.execute("UPDATE agents SET active=0")
            for a in cfg["agents"]:
                self.db.execute("""INSERT INTO agents(id,role,goal_ref) VALUES(?,?,?)
                    ON CONFLICT(id) DO UPDATE SET role=excluded.role,goal_ref=excluded.goal_ref,active=1""",
                                (a["id"], a["role"], a["goal_ref"]))
                self.db.execute("INSERT OR IGNORE INTO work VALUES(?,0,?,?)", (a["id"],
                                dumps({"scopes": [], "needs": [], "offers": [], "questions": [], "summary": ""}), self.now()))
            self.event("config.changed", "user", str(rev), {"hash": preview["new_hash"]})
            self.refresh_config()
            return {"rev": rev, "changed": True}
