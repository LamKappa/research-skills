from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any
from .common import dumps, loads, require


@dataclass
class _AdmissionSnapshot:
    owner: Any
    agent: str
    config_rev: int
    work: dict[str, Any]
    focus: Any
    mode: str
    scope: frozenset[str]
    allowed: frozenset[str]
    active: bool = True
    dependency_closure: set[str] | None = None


class Policy:
    @contextmanager
    def _admission_snapshot(self, aid: str):
        """Share immutable receiver state only inside one caller-owned transaction.

        The caller must not change work, focus, usages or dependencies inside
        this scope. Prepare and emit each create a fresh scope; a snapshot is
        never retained on the Engine or accepted after its scope has ended.
        """
        require(self.db.in_transaction, "admission snapshot requires an active transaction")
        self.agent(aid)
        work = self._work(aid)
        focus = self.db.execute("SELECT * FROM focus WHERE agent=?", (aid,)).fetchone()
        mode = focus["mode"] if focus and self.config["modules"]["focus"] else "open"
        scope = frozenset(loads(focus["scopes"])) if focus and mode != "open" else frozenset(work["scopes"])
        allowed = frozenset(loads(focus["allowed_requests"])) if focus else frozenset()
        snapshot = _AdmissionSnapshot(self, aid, self.config_rev, work, focus, mode, scope, allowed)
        try:
            yield snapshot
        finally:
            snapshot.active = False

    def _check_admission_snapshot(self, aid: str, snapshot: _AdmissionSnapshot) -> None:
        require(isinstance(snapshot, _AdmissionSnapshot) and snapshot.active
                and snapshot.owner is self and snapshot.agent == aid
                and snapshot.config_rev == self.config_rev and self.db.in_transaction,
                "admission snapshot is expired or belongs to another receiver/transaction")

    def _peer_allowed(self, sender: str, recipient: str) -> bool:
        """Explicit optional collaboration bounds; role prose is never executable policy."""
        if sender == "user":
            return True
        limits = self._collaboration_limits
        if sender not in limits or recipient not in limits:
            return False
        return ((limits[sender] is None or recipient in limits[sender])
                and (limits[recipient] is None or sender in limits[recipient]))

    def _route_peer_allowed(self, msg: dict[str, Any], recipient: str) -> bool:
        # Corrections must reach existing affected readers. Typed replies and
        # follow-ups keep an already established request able to close even if
        # collaboration boundaries change after the request was accepted.
        if msg["kind"] == "correction" or msg["sender_kind"] == "user":
            return True
        meta = msg["metadata"]
        if msg["kind"] == "discovery" and msg.get("replaces"):
            old = self.db.execute("SELECT sender FROM messages WHERE id=?", (msg["replaces"],)).fetchone()
            if old and old[0] == msg["sender"]:
                return True  # Only the typed revise interface can set replaces.
        if (msg["kind"] == "discovery" and isinstance(meta.get("label"), str)
                and isinstance(meta.get("object"), str)):
            obj = self.db.execute("SELECT owner FROM objects WHERE id=?", (meta["object"],)).fetchone()
            if obj and obj[0] == msg["sender"]:
                # The immutable maintained object authenticates this typed
                # notice; a later label move must not hide an unread change.
                return True
        rid = meta.get("request") if msg["kind"] == "reply" else meta.get("followup_of")
        if isinstance(rid, str) and msg.get("parent") == rid:
            r = self.db.execute("""SELECT r.target,m.thread FROM requests r
                JOIN messages m ON m.id=r.id WHERE r.id=?""", (rid,)).fetchone()
            if r and r["thread"] == msg.get("thread"):
                waiter = recipient if msg["kind"] == "reply" else msg["sender"]
                if self.db.execute("SELECT 1 FROM request_waiters WHERE request=? AND agent=? AND resolved_at IS NULL",
                                   (rid, waiter)).fetchone():
                    if (msg["kind"] == "reply" and r["target"] == msg["sender"]
                            and meta.get("action") in {"accept", "answer", "defer", "decline", "need_more"}):
                        return True
                    if msg["kind"] == "request" and r["target"] == recipient:
                        return True
        return self._peer_allowed(msg["sender"], recipient)

    def _msg(self, mid: str, *, metadata_only: bool = False,
             include_summary: bool = False) -> dict[str, Any]:
        columns = "seq,id,sender,sender_kind,kind,title,scopes,tags,metadata,evidence,claim,thread,parent,replaces,lifecycle,created,archived_at" if metadata_only else "*"
        if metadata_only and include_summary:
            columns += ",summary"
        r = self.db.execute(f"SELECT {columns} FROM messages WHERE id=?", (mid,)).fetchone()
        require(r is not None, f"unknown message: {mid}")
        d = dict(r)
        for k in ("scopes", "tags", "metadata", "evidence"):
            d[k] = loads(d[k])
        return d

    def _work(self, aid: str) -> dict[str, Any]:
        row = self.db.execute("SELECT * FROM work WHERE agent=?", (aid,)).fetchone()
        return {**loads(row["data"]), "rev": row["rev"], "updated": row["updated"]}

    def _ancestors(self, mid: str) -> set[str]:
        rows = self.db.execute("""WITH RECURSIVE chain(id) AS (
            SELECT ? UNION SELECT d.parent FROM dependencies d JOIN chain c ON d.child=c.id)
            SELECT id FROM chain""", (mid,)).fetchall()
        return {r[0] for r in rows}

    def _ancestor_union(self, roots: set[str]) -> set[str]:
        if not roots:
            return set()
        return {r[0] for r in self.db.execute("""WITH RECURSIVE chain(id) AS (
            SELECT value FROM json_each(?) UNION
            SELECT d.parent FROM dependencies d JOIN chain c ON d.child=c.id)
            SELECT id FROM chain""", (dumps(sorted(roots)),))}

    def _current_dependency_closure(self, aid: str, focus: Any, work: dict[str, Any],
                                    *, _context: _AdmissionSnapshot | None = None) -> set[str]:
        if _context is not None:
            self._check_admission_snapshot(aid, _context)
            if _context.dependency_closure is not None:
                return _context.dependency_closure
        roots = set(loads(focus["dependencies"])) if focus else set()
        active_scopes = set(loads(focus["scopes"])) if focus and focus["mode"] != "open" else set(work["scopes"])
        for row in self.db.execute("SELECT message,scope FROM usages WHERE agent=?", (aid,)):
            if row["scope"] in active_scopes:
                roots.add(row["message"])
        closure = self._ancestor_union(roots)
        if _context is not None:
            _context.dependency_closure = closure
        return closure

    def _descendants(self, mid: str) -> set[str]:
        rows = self.db.execute("""WITH RECURSIVE chain(id) AS (
            SELECT ? UNION SELECT d.child FROM dependencies d JOIN chain c ON d.parent=c.id)
            SELECT id FROM chain""", (mid,)).fetchall()
        return {r[0] for r in rows}

    def _route(self, msg: dict[str, Any], explicit: dict[str, str] | None,
               transfers: dict[str, str] | None = None) -> list[dict[str, Any]]:
        require(transfers is None or isinstance(transfers, dict), "transfers must map agent ids to reasons")
        transfers = transfers or {}
        candidates = []
        if explicit is not None:
            require(isinstance(explicit, dict), "to must map agent ids to relevance reasons")
            for aid, reason in explicit.items():
                self.agent(aid)
                require(aid != msg["sender"], "do not address yourself")
                require(self._route_peer_allowed(msg, aid),
                        f"collaboration boundary excludes recipient: {aid}")
                from .common import text
                text(reason, "recipient reason", 600)
                candidates.append({"agent": aid, "score": 100, "code": "EXPLICIT_REASON", "reason": reason,
                                   "work_rev": self._work(aid)["rev"]})
            return candidates
        self.enabled("routing")
        for aid in transfers:
            self.agent(aid)
        for a in self.db.execute("SELECT id FROM agents WHERE active=1 ORDER BY id"):
            aid = a[0]
            if aid == msg["sender"] or not self._route_peer_allowed(msg, aid):
                continue
            w = self._work(aid)
            shared = sorted(set(w["scopes"]) & set(msg["scopes"]))
            needed = sorted(set(w["needs"]) & set(msg["tags"]))
            question = sorted(set(w["questions"]) & set(msg["tags"]))
            if aid in transfers:
                from .common import text
                why = text(transfers[aid], "transfer rationale", 600)
                score, code = 65 + 5 * bool(needed), "TRANSFER_CANDIDATE"
            elif shared:
                score, code, why = 80 + 5 * bool(question), "SHARED_OBJECT", ",".join(shared)
            elif needed:
                score, code, why = 60, "NEED_MATCH_TRANSFER", ",".join(needed)
            else:
                continue
            muted = self.db.execute("SELECT tag FROM feedback WHERE agent=? AND sender=? AND until_at>?",
                                    (aid, msg["sender"], self.now())).fetchall()
            if set(msg["tags"]) & {r[0] for r in muted}:
                continue
            candidates.append({"agent": aid, "score": score, "code": code, "reason": why, "work_rev": w["rev"]})
        return sorted(candidates, key=lambda c: (-c["score"], c["agent"]))[:self.policy["fanout"]]

    def _impact_current(self, aid: str, msg: dict[str, Any], f: Any, work: dict[str, Any],
                        *, _context: _AdmissionSnapshot | None = None) -> bool:
        # New notices identify one root; legacy stored notices may still carry
        # their original affected-ID list. Neither field is publishable by an
        # ordinary sender: the typed correction interfaces own this metadata.
        affected_root = msg["metadata"].get("affected_root")
        legacy_affected = set(msg["metadata"].get("affects", []))
        if not affected_root and not legacy_affected:
            return False
        closure = self._current_dependency_closure(aid, f, work, _context=_context)
        # A current ancestor intersects descendants(root) exactly when root is
        # itself a current ancestor. This avoids expanding a large affected set
        # during every Hook admission check, including before alerts are saved.
        return affected_root in closure or bool(closure & legacy_affected)

    def _request_for_message(self, aid: str, msg: dict[str, Any]):
        """A typed follow-up keeps the original logical request's permissions and lifecycle."""
        if msg["kind"] != "request":
            return None
        direct = self.db.execute("SELECT * FROM requests WHERE id=?", (msg["id"],)).fetchone()
        if direct is not None:
            return direct
        parent = msg["metadata"].get("followup_of")
        if not isinstance(parent, str) or msg.get("parent") != parent:
            return None
        request = self.db.execute("SELECT * FROM requests WHERE id=? AND target=?", (parent, aid)).fetchone()
        thread = self.db.execute("SELECT thread FROM messages WHERE id=?", (parent,)).fetchone()
        return request if request is not None and thread and thread[0] == msg.get("thread") else None

    def admission(self, aid: str, msg: dict[str, Any], delivery: Any = None,
                  *, _context: _AdmissionSnapshot | None = None) -> dict[str, Any]:
        """Pure evaluation shared by Hook, sync, HOT and read-only observation."""
        if _context is None:
            self.agent(aid)
        else:
            self._check_admission_snapshot(aid, _context)
        if msg["lifecycle"] != "stored":
            return {"state": "not_applicable", "reason": "INACTIVE_MESSAGE", "priority": 99}
        if (msg["kind"] == "reply" and msg["metadata"].get("request")
                and self._closed_request_response(aid, msg["id"])):
            return {"state": "not_applicable", "reason": "REQUEST_DEPENDENCY_CLOSED", "priority": 99}
        live = self._request_for_message(aid, msg)
        obligation = live and (live["type"] == "clarification" or live["state"] == "accepted") and live["state"] in {"proposed", "accepted", "deferred"}
        if delivery is not None and delivery["handled_at"] is not None and not obligation:
            return {"state": "not_applicable", "reason": "ALREADY_HANDLED", "priority": 99}
        if _context is None:
            w = self._work(aid)
            f = self.db.execute("SELECT * FROM focus WHERE agent=?", (aid,)).fetchone()
            mode = f["mode"] if f and self.config["modules"]["focus"] else "open"
            scope = set(loads(f["scopes"])) if f and mode != "open" else set(w["scopes"])
            allowed = set(loads(f["allowed_requests"])) if f else set()
        else:
            w, f, mode, scope, allowed = (_context.work, _context.focus, _context.mode,
                                          _context.scope, _context.allowed)
        relevant = bool(scope & set(msg["scopes"]))
        critical = msg["kind"] == "correction" and self._impact_current(aid, msg, f, w, _context=_context)
        if critical:
            return {"state": "eligible", "reason": "CURRENT_DEPENDENCY_REVIEW", "priority": 0}
        if (not live and msg["kind"] in {"discovery", "reply"}
                and not self._route_peer_allowed(msg, aid)):
            return {"state": "not_applicable", "reason": "COLLABORATION_BOUNDARY", "priority": 90}
        request = live
        logical_id = request["id"] if request is not None else msg["id"]
        if request:
            if request["state"] in {"resolved", "declined", "cancelled", "response_proposed", "needs_information"}:
                return {"state": "not_applicable", "reason": "REQUEST_CLOSED", "priority": 99}
            if request["state"] == "deferred" and request["defer_until"] and request["defer_until"] > self.now():
                return {"state": "deferred", "reason": "EXPLICIT_DEFERRAL", "priority": 70}
        if mode == "protected":
            if msg["kind"] == "request" and logical_id not in allowed:
                return {"state": "deferred", "reason": "FOCUS_PROTECTED_NEW_WORK", "priority": 70}
            if msg["kind"] == "note":
                return {"state": "deferred", "reason": "FOCUS_PROTECTED_ADVICE", "priority": 70}
            if not relevant and logical_id not in allowed:
                return {"state": "deferred", "reason": "FOCUS_UNRELATED", "priority": 70}
        elif mode == "focused":
            if msg["kind"] == "request" and (not request or request["type"] == "collaboration") and logical_id not in allowed:
                return {"state": "deferred", "reason": "FOCUS_DEFERRED_INVITATION", "priority": 70}
            if not relevant and msg["kind"] not in {"reply", "correction"} and logical_id not in allowed:
                return {"state": "deferred", "reason": "FOCUS_UNRELATED", "priority": 70}
        # Old objects do not automatically apply to new work. Explicit transfer/notes are still permitted.
        route = loads(delivery["route"], {}) if delivery is not None else {}
        if route.get("code") == "SHARED_OBJECT" and not set(w["scopes"]) & set(msg["scopes"]):
            return {"state": "not_applicable", "reason": "WORK_SCOPE_CHANGED", "priority": 90}
        if (route.get("code") == "NEED_MATCH_TRANSFER" and
                not set(w["needs"]) & set(msg["tags"]) and not set(w["scopes"]) & set(msg["scopes"])):
            return {"state": "not_applicable", "reason": "WORK_NEED_CHANGED", "priority": 90}
        priority = {"correction": 5, "reply": 15, "request": 30, "discovery": 40, "note": 50}.get(msg["kind"], 45)
        if request and request["type"] == "clarification":
            priority = 10
        return {"state": "eligible", "reason": "RELEVANT_NOW" if relevant else "ORDINARY_WINDOW",
                "priority": priority}

    def discover(self, session: str, tags: list[str]) -> dict[str, Any]:
        from .common import tokens
        aid = self.actor(session)
        wanted = set(tokens(tags, "discovery tags"))
        peers = []
        for p in self.team():
            overlap = wanted & set(p["work"]["offers"])
            if p["id"] != aid and overlap and self._peer_allowed(aid, p["id"]):
                peers.append({"agent": p["id"], "offers": sorted(overlap), "focus": p["focus"],
                              "possibly_stale": p["possibly_stale"]})
        items = []
        if wanted:
            parameters = sorted(wanted)
            placeholders = ",".join("?" for _ in parameters)
            for r in self.db.execute(f"""SELECT id FROM messages
                    WHERE lifecycle='stored' AND kind='discovery'
                        AND EXISTS(SELECT 1 FROM json_each(messages.tags) AS tag
                                   WHERE tag.value IN ({placeholders}))
                    ORDER BY seq DESC LIMIT 10""", parameters):
                m = self._msg(r[0], metadata_only=True, include_summary=True)
                items.append({"id": m["id"], "title": m["title"], "summary": m["summary"],
                              "scopes": m["scopes"], "claim": m["claim"],
                              "interpretation": "candidate only; recheck assumptions in your model"})
        return {"peers": peers, "candidates": items, "not_a_task_assignment": True}
