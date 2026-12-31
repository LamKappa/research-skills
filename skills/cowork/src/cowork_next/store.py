from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import os
import sqlite3
import time
import tomllib
from typing import Any, Iterator
from . import SCHEMA_VERSION, __version__
from .common import CoworkError, require, dumps, loads, digest, uid, safe_path, ident
from .config import DEFAULTS, ordinary_reminder_policy, parse_config


class Store:
    def __init__(self, root: str | Path, *, readonly: bool = False, timeout: float = 5.0,
                 clock: Any = None):
        from .common import require_active
        require_active(Path(root))
        self.root = Path(root).expanduser().resolve()
        self.path = safe_path(self.root, "cowork/.state/coordination.sqlite3", must_exist=True)
        self.readonly = readonly
        self.now = clock or time.time
        mode = "ro" if readonly else "rw"
        self.db = sqlite3.connect(self.path.as_uri() + "?mode=" + mode, uri=True,
                                  isolation_level=None, timeout=timeout)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        if readonly:
            self.db.execute("PRAGMA query_only=ON")
        try:
            meta = dict(self.db.execute("SELECT key,value FROM meta"))
            require(int(meta.get("schema", -1)) == SCHEMA_VERSION, "unknown schema; no automatic migration")
            require(Path(meta.get("root", "")).resolve() == self.root, "project root mismatch; do not relocate live state")
            self.project_id = meta["project_id"]
            self.refresh_config()
        except Exception:
            self.db.close()
            raise

    @classmethod
    def initialize(cls, root: str | Path, raw_config: str) -> dict[str, Any]:
        from .common import require_active
        require_active(Path(root))
        root = Path(root).expanduser().resolve()
        require(root.is_dir(), "project directory does not exist")
        require(not (root / ".cowork-distribution").exists() and not ((root / "install.py").is_file() and (root / "SKILL.md").is_file()), "do not initialize the distribution directory")
        cfg = parse_config(raw_config)
        path = safe_path(root, "cowork/.state/coordination.sqlite3")
        path.parent.mkdir(parents=True, exist_ok=True)
        # O_EXCL + a separate advisory lock serializes concurrent first initialization.
        import fcntl
        lock = safe_path(root, "cowork/.state/init.lock")
        with lock.open("a+b") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            if path.exists():
                with cls(root) as s:
                    require(s.config_hash == digest(raw_config.encode()), "existing config differs; use config apply")
                    return s.envelope({"initialized": False})
            import tempfile
            fd, temporary = tempfile.mkstemp(prefix=".init-", dir=path.parent)
            os.close(fd)
            try:
                conn = sqlite3.connect(temporary, isolation_level=None)
                try:
                    # DELETE journal is intentional: does not depend on patched WAL runtimes.
                    conn.execute("PRAGMA journal_mode=DELETE")
                    conn.execute("PRAGMA synchronous=FULL")
                    schema = Path(__file__).with_name("schema.sql").read_text()
                    conn.executescript("BEGIN IMMEDIATE;\n" + schema)
                    project_id = uid("project")
                    now = time.time()
                    conn.executemany("INSERT INTO meta VALUES(?,?)", [
                        ("schema", str(SCHEMA_VERSION)), ("project_id", project_id),
                        ("root", str(root)), ("release", __version__)])
                    conn.execute("INSERT INTO configs VALUES(?,?,?,?,?)", (1, raw_config,
                                 digest(raw_config.encode()), dumps(cfg), now))
                    for a in cfg["agents"]:
                        conn.execute("INSERT INTO agents(id,role,goal_ref) VALUES(?,?,?)",
                                     (a["id"], a["role"], a["goal_ref"]))
                        conn.execute("INSERT INTO work VALUES(?,?,?,?)", (a["id"], 0,
                                     dumps({"scopes": [], "needs": [], "offers": [], "questions": [], "summary": ""}), now))
                    conn.commit()
                finally:
                    conn.close()
                os.chmod(temporary, 0o600)
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        with cls(root) as s:
            return s.envelope({"initialized": True})

    def refresh_config(self) -> None:
        r = self.db.execute("SELECT * FROM configs ORDER BY rev DESC LIMIT 1").fetchone()
        require(r is not None, "missing configuration snapshot")
        self.config = loads(r["normalized"])
        # New optional policy defaults apply to older normalized snapshots in
        # memory; opening a project never rewrites its reviewed configuration.
        self.config["policy"] = DEFAULTS | self.config["policy"]
        # A prior release persisted its defaults in normalized snapshots. For
        # these two reminder settings, only the approved raw TOML distinguishes
        # an explicit user value from an inherited default. Never read the
        # possibly un-applied on-disk configuration or reinterpret other fields.
        explicit_policy = tomllib.loads(r["raw"]).get("policy", {})
        self.config["policy"].update(ordinary_reminder_policy(explicit_policy))
        self.config_rev = r["rev"]
        self.config_hash = r["hash"]
        self.policy = self.config["policy"]
        self._collaboration_limits = {
            a["id"]: frozenset(a["collaborators"]) if "collaborators" in a else None
            for a in self.config["agents"]
        }

    def config_drift(self) -> bool:
        p = safe_path(self.root, "cowork/project.toml")
        return not p.is_file() or digest(p.read_bytes()) != self.config_hash

    @contextmanager
    def tx(self, *, allow_config_drift: bool = False) -> Iterator[sqlite3.Connection]:
        require(not self.readonly, "read-only observer cannot mutate state")
        require(not self.db.in_transaction, "nested transaction is not allowed")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.refresh_config()
            require(allow_config_drift or not self.config_drift(), "configuration file changed: preview/apply it explicitly")
            yield self.db
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def envelope(self, result: Any) -> dict[str, Any]:
        return {"schema_version": SCHEMA_VERSION, "release": __version__,
                "project_id": self.project_id, "result": result}

    def event(self, kind: str, actor: str, entity: str, data: dict[str, Any]) -> int:
        cur = self.db.execute("INSERT INTO events(id,kind,actor,entity,data,created) VALUES(?,?,?,?,?,?)",
                              (uid("event"), kind, actor, entity, dumps(data), self.now()))
        return int(cur.lastrowid)

    def agent(self, aid: str) -> sqlite3.Row:
        ident(aid, "agent", 64)
        r = self.db.execute("SELECT * FROM agents WHERE id=? AND active=1", (aid,)).fetchone()
        require(r is not None, f"unknown or inactive agent: {aid}")
        return r

    def actor(self, session: str) -> str:
        ident(session, "session", 180)
        r = self.db.execute("SELECT agent FROM sessions WHERE id=? AND active=1", (session,)).fetchone()
        require(r is not None and r["agent"], "session is not bound; explicit join required")
        self.agent(r["agent"])
        return r["agent"]

    @staticmethod
    def _request_response_join_sql() -> str:
        # Ordinary thread replies also have a request parent. Only the typed
        # response contract links their visibility to a requester's dependency.
        return """LEFT JOIN requests response_request ON m.kind='reply'
            AND response_request.id=m.parent AND response_request.target=m.sender
            AND json_type(m.metadata,'$.request')='text'
            AND json_extract(m.metadata,'$.request')=m.parent
            AND json_extract(m.metadata,'$.action') IN('accept','answer','defer','decline','need_more')
            AND EXISTS(SELECT 1 FROM messages original
                WHERE original.id=m.parent AND original.thread IS m.thread)"""

    def _closed_request_response(self, aid: str, mid: str) -> bool:
        return self.db.execute("SELECT 1 FROM messages m " + self._request_response_join_sql() + """
            JOIN request_waiters waiter ON waiter.request=response_request.id
            WHERE m.id=? AND waiter.agent=? AND waiter.resolved_at IS NOT NULL""",
            (mid, aid)).fetchone() is not None

    def _queue_deliveries_sql(self, *, presentation: bool = False) -> str:
        """Shared FROM/WHERE clause, parameterized by recipient; admission still applies."""
        closed_states = "'resolved','declined','cancelled'"
        handled = "d.handled_at IS NULL"
        if presentation:
            closed_states += ",'response_proposed','needs_information'"
            handled = """(d.handled_at IS NULL OR (
                COALESCE(direct_request.state,followup_request.state) IN('proposed','accepted','deferred')
                AND (COALESCE(direct_request.type,followup_request.type)='clarification'
                     OR COALESCE(direct_request.state,followup_request.state)='accepted')))"""
        return f"""FROM deliveries d JOIN messages m ON m.id=d.message
            LEFT JOIN requests direct_request ON m.kind='request' AND direct_request.id=m.id
            LEFT JOIN requests followup_request ON m.kind='request' AND direct_request.id IS NULL
                AND followup_request.id=m.parent AND followup_request.target=d.agent
                AND json_type(m.metadata,'$.followup_of')='text'
                AND json_extract(m.metadata,'$.followup_of')=m.parent
                AND EXISTS(SELECT 1 FROM messages original
                    WHERE original.id=m.parent AND original.thread IS m.thread)
            {self._request_response_join_sql()}
            LEFT JOIN request_waiters closed_waiter ON closed_waiter.request=response_request.id
                AND closed_waiter.agent=d.agent AND closed_waiter.resolved_at IS NOT NULL
            WHERE d.agent=? AND m.lifecycle='stored' AND {handled}
                AND COALESCE(direct_request.state,followup_request.state,'') NOT IN({closed_states})
                AND closed_waiter.request IS NULL"""

    def _pending_count(self, aid: str) -> int:
        """Count unhandled active deliveries without treating closed request history as load."""
        return self.db.execute("SELECT count(*) " + self._queue_deliveries_sql(), (aid,)).fetchone()[0]

    def enabled(self, module: str) -> None:
        require(self.config["modules"].get(module), f"module disabled: {module}; history retained")

    def idempotent(self, actor: str, key: str, operation: str, payload: dict[str, Any], action: Any) -> Any:
        ident(key, "idempotency key", 180)
        fp = digest({"operation": operation, "payload": payload})
        row = self.db.execute("SELECT * FROM idempotency WHERE actor=? AND key=?", (actor, key)).fetchone()
        if row:
            require(row["fingerprint"] == fp, "idempotency key reused with different content or operation")
            return loads(row["result"])
        result = action()
        self.db.execute("INSERT INTO idempotency VALUES(?,?,?,?,?,?)",
                        (actor, key, operation, fp, dumps(result), self.now()))
        return result

    def close(self) -> None:
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
