from __future__ import annotations

from typing import Any
from .common import require, text, ident, dumps, loads, digest


class Requests:
    @staticmethod
    def _blocker_route_reason(blocker: str) -> str:
        # Request/waiter records retain the full, validated 1200-character
        # purpose. A routing explanation has a separate 600-character limit.
        if len(blocker) <= 600:
            return blocker
        prefix = "Blocker summary: "
        suffix = "… [full blocker retained in request records]"
        return prefix + blocker[:600 - len(prefix) - len(suffix)] + suffix

    def request(self, session: str, key: str, data: dict[str, Any]) -> dict[str, Any]:
        allowed = {"target", "type", "object", "request_key", "question", "criteria", "blocker", "scopes", "tags"}
        require(set(data) <= allowed, "unknown request field")
        with self.tx():
            self.enabled("requests")
            aid = self.actor(session)
            def action():
                target = ident(data.get("target"), "target", 64)
                self.agent(target)
                require(target != aid, "request must address a peer")
                typ = data.get("type", "collaboration")
                require(typ in {"clarification", "collaboration"}, "invalid request type")
                obj = data.get("object")
                if typ == "clarification":
                    owner = self.db.execute("SELECT owner FROM objects WHERE id=?", (obj,)).fetchone()
                    require(owner and owner[0] == target, "clarification requires a registered object maintained by target")
                question = text(data.get("question"), "question", 4000)
                criteria = text(data.get("criteria"), "completion criteria", 1200)
                blocker = text(data.get("blocker"), "specific blocked work or purpose", 1200)
                route_reason = self._blocker_route_reason(blocker)
                rk = ident(data.get("request_key"), "shared question key", 180)
                existing = self.db.execute("""SELECT * FROM requests WHERE target=? AND request_key=?
                    AND state NOT IN('resolved','declined','cancelled')""", (target, rk)).fetchone()
                if existing:
                    msg = self._msg(existing["id"])
                    require((existing["object_id"], existing["type"], existing["criteria"], msg["body"]) ==
                            (obj, typ, criteria, question), "shared request key refers to a different question")
                    waiter = self.db.execute("SELECT resolved_at FROM request_waiters WHERE request=? AND agent=?",
                                             (existing["id"], aid)).fetchone()
                    require(waiter is not None or self._peer_allowed(aid, target),
                            f"collaboration boundary excludes recipient: {target}")
                    require(waiter is None or waiter[0] is None, "your dependency was already closed; use a new shared question key")
                    self.db.execute("INSERT OR IGNORE INTO request_waiters VALUES(?,?,?,NULL,NULL)",
                                    (existing["id"], aid, blocker))
                    # A later requester must be able to read an answer that predates its subscription.
                    # This is a delivery, not a fabricated read/acceptance receipt.
                    answer_id = existing["response_message"]
                    if answer_id and not self.db.execute("SELECT 1 FROM deliveries WHERE message=? AND agent=?", (answer_id, aid)).fetchone():
                        route = {"agent": aid, "code": "JOINED_EXISTING_REQUEST", "reason": route_reason,
                                 "score": 100, "work_rev": self._work(aid)["rev"]}
                        pending = self._pending_count(aid)
                        require(pending < self.policy["pending_limit"], "backpressure: existing answer cannot be delivered")
                        self.db.execute("""INSERT INTO deliveries(message,agent,route,score,work_rev,config_rev,created)
                            VALUES(?,?,?,?,?,?,?)""", (answer_id, aid, dumps(route), 100, route["work_rev"], self.config_rev, self.now()))
                    # Joining a question is participation, not a read receipt. Normal thread
                    # replies must reach later requesters as well as the original author.
                    if msg["thread"]:
                        self.db.execute("INSERT OR REPLACE INTO thread_members VALUES(?,?,?)",
                                        (msg["thread"], aid, self.now()))
                    self.event("request.joined", aid, existing["id"], {"existing_answer": answer_id})
                    return {"id": existing["id"], "thread": msg["thread"], "joined": True,
                            "state": existing["state"], "status_hint": "request-status"}
                scopes = list(data.get("scopes", []))
                require(self._peer_allowed(aid, target),
                        f"collaboration boundary excludes recipient: {target}")
                if obj and obj not in scopes:
                    scopes.append(obj)
                result = self._insert(aid, "agent", {"kind": "request", "title": "Clarification request" if typ == "clarification" else "Collaboration invitation",
                    "summary": criteria, "body": question, "scopes": scopes, "tags": data.get("tags", []),
                    "metadata": {"type": typ, "blocker": blocker, "criteria": criteria}},
                    force_to={target: route_reason}, internal=True)
                rid = result["id"]
                self.db.execute("""INSERT INTO requests(id,target,requester,type,object_id,request_key,criteria,blocker,updated)
                    VALUES(?,?,?,?,?,?,?,?,?)""", (rid, target, aid, typ, obj, rk, criteria, blocker, self.now()))
                self.db.execute("INSERT INTO request_waiters VALUES(?,?,?,NULL,NULL)", (rid, aid, blocker))
                result["recipients"] = [{"agent": target, **self.admission(target, self._msg(rid))}]
                result["state"] = "proposed"
                return result
            return self.idempotent(aid, key, "request", data, action)

    def request_status(self, rid: str, *, limit: int = 20, offset: int = 0,
                       cursor: str | None = None) -> dict[str, Any]:
        from .common import bounded_int
        ident(rid, "request id")
        bounded_int(limit, "waiter limit", 1, 64)
        bounded_int(offset, "waiter offset", 0, 1000000)
        require(offset == 0 or cursor is not None,
                "continuation requires --cursor; restart request-status without --offset")
        own_snapshot = not self.db.in_transaction
        if own_snapshot:
            self.db.execute("BEGIN")
        try:
            r = self.db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
            require(r is not None, "unknown request")
            # Each individual read is consistent, and the cursor also binds the
            # cross-call waiter/answer state. A newly joined earlier-sorting
            # waiter or changed receipt cannot silently shift the next page.
            waiters = [dict(w) for w in self.db.execute("""SELECT w.agent,w.resolved_at,d.read_at,d.handled_at
                FROM request_waiters w LEFT JOIN deliveries d ON d.message=? AND d.agent=w.agent
                WHERE w.request=? ORDER BY w.agent""", (r["response_message"], rid))]
            query = digest({"project": self.project_id, "kind": "request-status", "id": rid})
            snapshot = digest({"request": dict(r), "waiters": waiters})
            start = self._view_offset(cursor, query, snapshot, len(waiters))
            require(offset == 0 or offset == start, "offset does not match cursor")
            rows = waiters[start:start + limit]
            next_offset = start + len(rows) if start + len(rows) < len(waiters) else None
            return {"id": rid, "target": r["target"], "original_requester": r["requester"],
                    "type": r["type"], "object": r["object_id"], "state": r["state"],
                    "rev": r["rev"], "answer": r["response_message"],
                    "total_waiters": len(waiters),
                    "pending_waiters": sum(w["resolved_at"] is None for w in waiters),
                    "waiters": [{"agent": w["agent"], "dependency_closed": w["resolved_at"] is not None,
                                 "resolved_at": w["resolved_at"], "answer_read_at": w["read_at"],
                                 "answer_handled_at": w["handled_at"]} for w in rows],
                    "next_offset": next_offset,
                    "next_cursor": self._view_cursor(query, snapshot, next_offset) if next_offset is not None else None,
                    "readonly": True,
                    "semantics": "Each requester closes only its own dependency after reading the actual answer; "
                                 "status never marks it read. Continue with next_cursor; a changed snapshot requires restarting."}
        finally:
            if own_snapshot:
                self.db.rollback()

    def respond(self, session: str, key: str, rid: str, action: str, answer: str,
                defer_seconds: int = 0, evidence: list[str] | None = None,
                depends_on: list[str] | None = None) -> dict[str, Any]:
        require(action in {"accept", "answer", "defer", "decline", "need_more"}, "unknown response action")
        answer = text(answer, "substantive response/reason", 32000)
        payload = {"id": rid, "action": action, "answer": answer, "defer_seconds": defer_seconds, "evidence": evidence or []}
        with self.tx():
            self.enabled("requests")
            aid = self.actor(session)
            depends = self._canonical_dependencies(depends_on)
            if depends:
                # Preserve fingerprints of retries recorded before this optional
                # field existed, including explicit empty dependency lists.
                payload["depends_on"] = depends
            def act():
                r = self.db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
                require(r and r["target"] == aid, "only requested recipient may respond")
                require(r["state"] not in {"resolved", "cancelled", "declined"}, "request already closed")
                require(r["state"] != "response_proposed" or action == "answer",
                        "request already has an answer; submit a revised answer or use requester followup")
                d = self.db.execute("SELECT read_at FROM deliveries WHERE message=? AND agent=?", (rid, aid)).fetchone()
                require(d and d[0] is not None, "read the request before responding")
                if action == "defer":
                    require(type(defer_seconds) is int and 60 <= defer_seconds <= 604800,
                            "deferral requires 60..604800 seconds and a concrete reason")
                old = self._msg(rid)
                waiters = {w[0]: "response to your pending request" for w in self.db.execute(
                    "SELECT agent FROM request_waiters WHERE request=? AND resolved_at IS NULL", (rid,))}
                result = self._insert(aid, "agent", {"kind": "reply", "title": "Request response: " + action,
                    "body": answer, "scopes": old["scopes"], "tags": old["tags"], "thread": old["thread"],
                    "parent": rid, "metadata": {"request": rid, "action": action}, "evidence": evidence or [],
                    "depends_on": depends},
                    force_to=waiters, internal=True)
                state = {"accept": "accepted", "answer": "response_proposed", "defer": "deferred",
                         "decline": "declined", "need_more": "needs_information"}[action]
                # Asking for missing information does not release an already declared
                # deferral. Only the recipient's accept/answer/decline or a new defer
                # decision changes that availability constraint.
                defer_until = (self.now() + defer_seconds if action == "defer" else
                               r["defer_until"] if action == "need_more" else None)
                self.db.execute("UPDATE requests SET state=?,rev=rev+1,defer_until=?,response_message=?,updated=? WHERE id=?",
                    (state, defer_until,
                     result["id"] if action == "answer" else None, self.now(), rid))
                if action in {"accept", "answer"}:
                    self.db.execute("INSERT OR REPLACE INTO commitments VALUES(?,?,?,?)", (aid, rid, state, self.now()))
                elif action in {"defer", "decline"}:
                    self.db.execute("UPDATE commitments SET state=?,updated=? WHERE agent=? AND request=?",
                                    (state, self.now(), aid, rid))
                self.event("request.responded", aid, rid, {"state": state, "reply": result["id"]})
                return {"id": rid, "state": state, "reply": result["id"], "not_resolved_until_requester_confirms": True}
            return self.idempotent(aid, key, "respond", payload, act)

    def resolve(self, session: str, rid: str, resolution: str) -> dict[str, Any]:
        resolution = text(resolution, "resolution", 1600)
        with self.tx():
            aid = self.actor(session)
            r = self.db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
            w = self.db.execute("SELECT * FROM request_waiters WHERE request=? AND agent=?", (rid, aid)).fetchone()
            require(r and w, "only an actual requester can resolve its dependency")
            if w["resolved_at"]:
                require(w["resolution"] == resolution, "resolution differs from existing record")
                return {"id": rid, "state": r["state"], "idempotent": True}
            require(r["state"] == "response_proposed" and r["response_message"], "a substantive answer is required")
            require(not self._provenance(r["response_message"]), "answer was withdrawn, challenged, or its evidence changed; obtain a revised answer")
            d = self.db.execute("SELECT read_at FROM deliveries WHERE message=? AND agent=?", (r["response_message"], aid)).fetchone()
            require(d and d[0] is not None, "read the actual answer before confirming")
            self.db.execute("UPDATE request_waiters SET resolved_at=?,resolution=? WHERE request=? AND agent=?",
                            (self.now(), resolution, rid, aid))
            left = self.db.execute("SELECT count(*) FROM request_waiters WHERE request=? AND resolved_at IS NULL", (rid,)).fetchone()[0]
            if not left:
                self.db.execute("UPDATE requests SET state='resolved',rev=rev+1,updated=? WHERE id=?", (self.now(), rid))
                self.db.execute("UPDATE commitments SET state='resolved',updated=? WHERE request=?", (self.now(), rid))
            self.event("request.waiter_resolved", aid, rid, {"remaining": left})
            return {"id": rid, "state": "resolved" if not left else "response_proposed", "remaining_waiters": left}

    def followup(self, session: str, key: str, rid: str, question: str) -> dict[str, Any]:
        question = text(question, "follow-up", 4000)
        with self.tx():
            aid = self.actor(session)
            def act():
                r = self.db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
                w = self.db.execute("SELECT * FROM request_waiters WHERE request=? AND agent=?", (rid, aid)).fetchone()
                require(r and w and w["resolved_at"] is None and r["state"] not in {"cancelled", "declined", "resolved"},
                        "not an active requester")
                old = self._msg(rid)
                state = r["state"]
                if state in {"needs_information", "response_proposed"}:
                    # A follow-up supplies information, not consent. Restore accepted
                    # work only when the recipient previously accepted or answered.
                    # Commitments are written by recipient actions, never by this path.
                    committed = self.db.execute("""SELECT 1 FROM commitments WHERE agent=? AND request=?
                        AND state IN('accepted','response_proposed','deferred')""", (r["target"], rid)).fetchone()
                    state = "deferred" if r["defer_until"] is not None else ("accepted" if committed else "proposed")
                metadata = {"followup_of": rid}
                if r["response_message"]:
                    # Keep the immutable answer addressable from the follow-up even
                    # though resolving the outstanding question now needs a new answer.
                    metadata["previous_answer"] = r["response_message"]
                self.db.execute("UPDATE requests SET state=?,rev=rev+1,response_message=NULL,updated=? WHERE id=?",
                                (state, self.now(), rid))
                reply = self._insert(aid, "agent", {"kind": "request", "title": "Request clarification", "body": question,
                    "scopes": old["scopes"], "thread": old["thread"], "parent": rid,
                    "metadata": metadata}, force_to={r["target"]: "existing request still needs clarification"}, internal=True)
                self.event("request.followup", aid, rid, {"message": reply["id"], "state": state,
                                                         "previous_state": r["state"], "previous_answer": r["response_message"]})
                return reply
            return self.idempotent(aid, key, "followup", {"request": rid, "question": question}, act)

    def cancel_request(self, session: str, rid: str, reason: str) -> dict[str, Any]:
        reason = text(reason, "cancellation reason", 800)
        with self.tx():
            aid = self.actor(session)
            w = self.db.execute("SELECT * FROM request_waiters WHERE request=? AND agent=?", (rid, aid)).fetchone()
            require(w, "not a requester")
            if w["resolved_at"] is not None:
                require(w["resolution"] == "cancelled: " + reason, "dependency already closed with a different outcome")
                return {"id": rid, "idempotent": True}
            self.db.execute("UPDATE request_waiters SET resolved_at=COALESCE(resolved_at,?),resolution=COALESCE(resolution,?) WHERE request=? AND agent=?",
                            (self.now(), "cancelled: " + reason, rid, aid))
            left = self.db.execute("SELECT count(*) FROM request_waiters WHERE request=? AND resolved_at IS NULL", (rid,)).fetchone()[0]
            if not left:
                self.db.execute("UPDATE requests SET state='cancelled',rev=rev+1,updated=? WHERE id=?", (self.now(), rid))
                self.db.execute("UPDATE commitments SET state='cancelled',updated=? WHERE request=?", (self.now(), rid))
            self.event("request.cancelled_by_waiter", aid, rid, {"remaining": left})
            return {"id": rid, "remaining_waiters": left}

    def request_link(self, session: str, rid: str, depends_on: str) -> dict[str, Any]:
        with self.tx():
            aid = self.actor(session)
            require(rid != depends_on, "request cannot depend on itself")
            require(self.db.execute("SELECT 1 FROM request_waiters WHERE request=? AND agent=?", (rid, aid)).fetchone(), "not a requester")
            require(self.db.execute("SELECT 1 FROM requests WHERE id=?", (depends_on,)).fetchone(), "unknown dependency")
            self.db.execute("INSERT OR IGNORE INTO request_links VALUES(?,?)", (rid, depends_on))
            reachable = {r[0] for r in self.db.execute("""WITH RECURSIVE reach(id) AS (
                SELECT depends_on FROM request_links WHERE request=? UNION
                SELECT l.depends_on FROM request_links l JOIN reach ON l.request=reach.id) SELECT id FROM reach""", (rid,))}
            cycle = rid in reachable
            self.event("request.dependency", aid, rid, {"depends_on": depends_on, "cycle": cycle})
            return {"cycle": cycle, "automatic_priority_escalation": False}

    def gate(self, session: str) -> dict[str, Any]:
        aid = self.actor(session)
        if not self.config["modules"]["gate"]:
            return {"allowed": True, "reason": "GATE_DISABLED"}
        f = self.db.execute("SELECT * FROM focus WHERE agent=?", (aid,)).fetchone()
        if f and f["mode"] == "protected":
            return {"allowed": True, "reason": "PROTECTED_HIGHER_PRIORITY_WORK"}
        blockers = []
        for r in self.db.execute("""SELECT r.*,d.eligible_checks FROM requests r JOIN deliveries d ON
            d.message=r.id AND d.agent=r.target WHERE r.target=? AND r.type='clarification'
            AND r.state IN('proposed','accepted','deferred')""", (aid,)):
            if r["eligible_checks"] >= self.policy["gate_after_checkpoints"] and self.admission(aid, self._msg(r["id"]))["state"] == "eligible":
                blockers.append(r["id"])
        return {"allowed": not blockers, "reason": "NECESSARY_CLARIFICATION_PENDING" if blockers else "NO_ELIGIBLE_BLOCKER",
                "requests": blockers, "scope": "only the explicit batch-run command; not arbitrary shell"}
