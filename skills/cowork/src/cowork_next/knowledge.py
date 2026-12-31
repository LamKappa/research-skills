from __future__ import annotations

import hashlib
from typing import Any
from .common import require, text, tokens, ident, safe_path, dumps, loads


_EvidenceCache = dict[str, tuple[tuple[int, int, int], str]]


class Knowledge:
    def _capture_evidence(self, refs: list[str], *,
                          cache: _EvidenceCache | None = None) -> list[dict[str, Any]]:
        require(isinstance(refs, list) and len(refs) <= 16, "at most 16 evidence references")
        result = []
        for ref in refs:
            text(ref, "evidence reference", 600)
            path = safe_path(self.root, ref.split("#", 1)[0], must_exist=True)
            before = path.stat()
            require(before.st_size <= 32 * 1024 * 1024, "evidence exceeds 32 MiB; reference a bounded report")
            before_state = (before.st_size, before.st_mtime_ns, before.st_ino)
            cached = cache.get(str(path)) if cache is not None else None
            if cached is not None:
                # A command shares one observation per physical path. Revalidate
                # the path and file state on every use; an intervening edit must
                # request a fresh check instead of trusting the cached digest.
                require(cached[0] == before_state, "evidence changed while reading; retry")
                sha256 = cached[1]
            else:
                h = hashlib.sha256()
                with path.open("rb") as f:
                    while chunk := f.read(65536):
                        h.update(chunk)
                sha256 = h.hexdigest()
            after = path.stat()
            require(before_state == (after.st_size, after.st_mtime_ns, after.st_ino),
                    "evidence changed while reading; retry")
            if cache is not None:
                cache[str(path)] = (before_state, sha256)
            result.append({"ref": ref, "sha256": sha256, "size": after.st_size})
        return result

    def _check_manifest(self, manifest: list[dict[str, Any]], *,
                        cache: _EvidenceCache | None = None) -> list[dict[str, Any]]:
        problems = []
        for e in manifest:
            try:
                now = self._capture_evidence([e["ref"]], cache=cache)[0]
                if now["sha256"] != e["sha256"]:
                    problems.append({"ref": e["ref"], "reason": "CONTENT_CHANGED"})
            except (OSError, ValueError, Exception) as exc:
                # Expected file/validation errors are surfaced; no repair or silent fallback.
                from .common import CoworkError
                if not isinstance(exc, (CoworkError, OSError, ValueError)):
                    raise
                problems.append({"ref": e["ref"], "reason": "SOURCE_UNAVAILABLE", "detail": str(exc)})
        return problems

    def _provenance(self, mid: str) -> list[dict[str, Any]]:
        problems = []
        checked_objects: set[str] = set()
        evidence_cache: _EvidenceCache = {}
        for ancestor in sorted(self._ancestors(mid)):
            m = self._msg(ancestor, metadata_only=True)
            if m["lifecycle"] != "stored":
                problems.append({"message": ancestor, "reason": "DEPENDENCY_INACTIVE"})
            for a in self.db.execute("SELECT source,reason FROM alerts WHERE target=?", (ancestor,)):
                problems.append({"message": ancestor, "source": a["source"], "reason": a["reason"]})
            problems.extend({"message": ancestor, **p}
                            for p in self._check_manifest(m["evidence"], cache=evidence_cache))
            for obj in set(m["scopes"]) - checked_objects:
                checked_objects.add(obj)
                row = self.db.execute("SELECT manifest FROM objects WHERE id=?", (obj,)).fetchone()
                if row:
                    problems.extend({"object": obj, **p}
                                    for p in self._check_manifest(loads(row[0]), cache=evidence_cache))
        return problems

    def register_object(self, session: str, object_id: str, kind: str, description: str,
                        evidence: list[str]) -> dict[str, Any]:
        ident(object_id, "object id")
        ident(kind, "object kind", 64)
        description = text(description, "object description", 2000)
        with self.tx():
            aid = self.actor(session)
            manifest = self._capture_evidence(evidence)
            require(manifest, "object registration needs a precise definition file")
            row = self.db.execute("SELECT * FROM objects WHERE id=?", (object_id,)).fetchone()
            if row:
                require((row["owner"], row["kind"], row["manifest"], row["description"]) ==
                        (aid, kind, dumps(manifest), description), "registered object is immutable; use a new version id")
                return {"id": object_id, "idempotent": True}
            self.db.execute("INSERT INTO objects VALUES(?,?,?,?,?,?)", (object_id, aid, kind, dumps(manifest), description, self.now()))
            self.event("object.registered", aid, object_id, {"kind": kind})
            return {"id": object_id, "maintainer": aid, "not_a_proof_of_correctness": True}

    def set_label(self, session: str, name: str, object_id: str, expected_rev: int) -> dict[str, Any]:
        ident(name, "label")
        with self.tx():
            self.enabled("knowledge")
            aid = self.actor(session)
            obj = self.db.execute("SELECT * FROM objects WHERE id=?", (object_id,)).fetchone()
            require(obj and obj["owner"] == aid, "only the object maintainer can designate this version")
            require(not self._check_manifest(loads(obj["manifest"])), "object files changed")
            old = self.db.execute("SELECT * FROM labels WHERE name=?", (name,)).fetchone()
            require((old["rev"] if old else 0) == expected_rev, "stale label revision")
            require(not old or old["owner"] == aid, "label maintained by another agent")
            self.db.execute("INSERT OR REPLACE INTO labels VALUES(?,?,?,?,?)", (name, object_id, aid, expected_rev + 1, self.now()))
            # Publish a notification and update the pointer in this same transaction.
            old_scope = old["object_id"] if old else object_id
            recipients = {a[0]: "an object label relevant to your current work changed" for a in self.db.execute("SELECT id FROM agents WHERE active=1")
                          if a[0] != aid and old_scope in self._work(a[0])["scopes"]}
            notice = self._insert(aid, "agent", {"kind": "discovery", "title": "Analysis object label changed",
                "body": f"Label {name} now refers to {object_id}. Existing work scopes were NOT migrated. Recheck applicability independently.",
                "scopes": [old_scope, object_id], "metadata": {"label": name, "object": object_id}},
                force_to=recipients, internal=True)
            self.event("object.label_changed", aid, name, {"object": object_id, "rev": expected_rev + 1})
            return {"label": name, "object": object_id, "rev": expected_rev + 1, "notice": notice["id"]}

    def use(self, session: str, mid: str, scope: str) -> dict[str, Any]:
        ident(scope, "usage scope")
        with self.tx():
            self.enabled("knowledge")
            aid = self.actor(session)
            self._msg(mid)
            warnings = self._provenance(mid)
            self.db.execute("INSERT OR IGNORE INTO usages VALUES(?,?,?)", (aid, mid, scope))
            self.event("dependency.used", aid, mid, {"scope": scope, "needs_review": bool(warnings)})
            return {"recorded": True, "warnings": warnings, "not_mathematical_certification": True}

    def unuse(self, session: str, mid: str, scope: str) -> dict[str, Any]:
        """Release only this agent's current usage; retain its audit history."""
        ident(scope, "usage scope")
        with self.tx():
            self.enabled("knowledge")
            aid = self.actor(session)
            mid = self._msg(mid, metadata_only=True)["id"]
            row = self.db.execute("SELECT * FROM usages WHERE agent=? AND message=? AND scope=?",
                                  (aid, mid, scope)).fetchone()
            if row is None:
                return {"agent": aid, "id": mid, "scope": scope, "released": False, "idempotent": True}
            # Schema 4 stores current uses without a timestamp. Recover the
            # first recorded declaration in this use/release interval; never
            # invent a time for a migrated registration without such an event.
            used = self.db.execute("""SELECT seq,created FROM events
                WHERE kind='dependency.used' AND actor=? AND entity=?
                    AND json_extract(data,'$.scope')=?
                    AND seq>COALESCE((SELECT max(seq) FROM events
                        WHERE kind='dependency.released' AND actor=? AND entity=?
                            AND json_extract(data,'$.scope')=?),0)
                ORDER BY seq LIMIT 1""", (aid, mid, scope, aid, mid, scope)).fetchone()
            registration = {**dict(row), "used_at": used["created"] if used else None,
                            "used_event": used["seq"] if used else None}
            self.db.execute("DELETE FROM usages WHERE agent=? AND message=? AND scope=?", (aid, mid, scope))
            self.event("dependency.released", aid, mid, {"scope": scope, "registration": registration})
            return {"agent": aid, "id": mid, "scope": scope, "released": True,
                    "registration": registration, "evidence_preserved": True}

    def _affected_recipients(self, target: str) -> tuple[set[str], set[str]]:
        # Keep the graph in relational state; do not hydrate every descendant's
        # body or serialize the whole affected set into each notification.
        rows = self.db.execute("""WITH RECURSIVE affected(id) AS (
            SELECT ? UNION SELECT d.child FROM dependencies d JOIN affected a ON d.parent=a.id)
            SELECT 'message' AS kind,id AS value FROM affected
            UNION SELECT 'agent',d.agent FROM deliveries d JOIN affected a ON a.id=d.message
                JOIN agents p ON p.id=d.agent AND p.active=1
            UNION SELECT 'agent',u.agent FROM usages u JOIN affected a ON a.id=u.message
                JOIN agents p ON p.id=u.agent AND p.active=1
            UNION SELECT 'agent',m.sender FROM messages m JOIN affected a ON a.id=m.id
                JOIN agents p ON p.id=m.sender AND p.active=1 WHERE m.sender_kind='agent'""", (target,))
        affected, agents = set(), set()
        for row in rows:
            (affected if row["kind"] == "message" else agents).add(row["value"])
        # An explicit focus dependency is also registered use, even when that
        # agent discovered the source without receiving an earlier delivery.
        for focus in self.db.execute("""SELECT f.agent,f.dependencies FROM focus f
                JOIN agents a ON a.id=f.agent AND a.active=1"""):
            if affected & set(loads(focus["dependencies"])):
                agents.add(focus["agent"])
        return affected, agents

    def _invalidate(self, target: str, cause: str, reason: str) -> None:
        affected, agents = self._affected_recipients(target)
        notice = self._msg(cause)
        for mid in affected:
            self.db.execute("INSERT OR IGNORE INTO alerts VALUES(?,?,?,?)", (mid, cause, reason, self.now()))
            self.db.execute("DELETE FROM hot WHERE message=?", (mid,))
        agents.discard(notice["sender"])
        agents = {a for a in agents if self.db.execute("SELECT 1 FROM agents WHERE id=? AND active=1", (a,)).fetchone()}
        if notice["kind"] == "correction":
            for aid in agents:
                self.db.execute("""INSERT OR IGNORE INTO deliveries(message,agent,route,score,work_rev,config_rev,created)
                    VALUES(?,?,?,?,?,?,?)""", (cause, aid, dumps({"code": "USED_DEPENDENCY", "reason": reason}),
                    200, self._work(aid)["rev"], self.config_rev, self.now()))
        elif agents:
            self._insert("system", "system", {"kind": "correction", "title": "A referenced item changed",
                "body": f"Source {target} changed via {cause}. Review dependent results; they are not automatically false.",
                "scopes": sorted(set(self._msg(target)["scopes"])),
                "metadata": {"affected_root": target, "affected_count": len(affected),
                             "cause": cause, "reason": reason}, "claim": "REVIEW"},
                force_to={a: "registered consumer or dependent author" for a in agents}, internal=True)
        self.event("dependency.review_required", notice["sender"], target,
                   {"source": cause, "affected_root": target, "affected_count": len(affected)})

    def correct(self, session: str | None, key: str, target: str, action: str, explanation: str,
                evidence: list[str] | None = None) -> dict[str, Any]:
        require(action in {"withdraw", "challenge"}, "use revise for replacement; supported actions: withdraw/challenge")
        explanation = text(explanation, "correction explanation", 8000)
        with self.tx():
            actor = self.actor(session) if session else "user"
            payload = {"target": target, "action": action, "explanation": explanation, "evidence": evidence or []}
            def act():
                old = self._msg(target)
                require(old["lifecycle"] == "stored", "source is already inactive")
                if action == "withdraw":
                    require(old["sender"] == actor, "cannot withdraw another author's message")
                    require(old["kind"] != "request", "cancel requests through the request workflow")
                    require(actor != "user" or old["kind"] == "note", "user may withdraw its own notes, not research results")
                affected, agents = self._affected_recipients(target)
                agents.discard(actor)
                result = self._insert(actor, "user" if actor == "user" else "agent", {
                    "kind": "correction", "title": "Withdrawal" if action == "withdraw" else "Challenge requiring review",
                    "body": explanation, "scopes": old["scopes"], "thread": old["thread"], "parent": target,
                    "metadata": {"affected_root": target, "affected_count": len(affected), "action": action},
                    "evidence": evidence or [], "claim": "REVIEW"},
                    force_to={a: "previous recipient or dependent researcher" for a in agents}, internal=True)
                if action == "withdraw":
                    self.db.execute("UPDATE messages SET lifecycle='withdrawn' WHERE id=?", (target,))
                self._invalidate(target, result["id"], "WITHDRAWN_SOURCE" if action == "withdraw" else "CHALLENGED_SOURCE")
                return result
            return self.idempotent(actor, key, "correction", payload, act)

    def revise(self, session: str, key: str, target: str, data: dict[str, Any]) -> dict[str, Any]:
        require(data.get("kind", "discovery") == "discovery", "revision must remain a discovery")
        require(set(data.get("metadata", {})) <= {"assumptions", "parameters", "information_model", "open_questions"}, "reserved metadata field")
        with self.tx():
            aid = self.actor(session)
            def act():
                old = self._msg(target)
                require(old["sender"] == aid and old["kind"] == "discovery" and old["lifecycle"] == "stored", "can only revise own active discovery")
                _, agents = self._affected_recipients(target)
                agents.discard(aid)
                result = self._insert(aid, "agent", {**data, "replaces": target},
                                      force_to={a: "revision of a result you received or used" for a in agents}, internal=True)
                self.db.execute("UPDATE messages SET lifecycle='superseded' WHERE id=?", (target,))
                self._invalidate(target, result["id"], "SOURCE_REVISED")
                return result
            return self.idempotent(aid, key, "revise", {"target": target, "data": data}, act)

    def check_provenance(self, session: str, mid: str, *, notify: bool = False) -> dict[str, Any]:
        with self.tx():
            aid = self.actor(session)
            problems = self._provenance(mid)
            notice = None
            physical = [p for p in problems if p.get("reason") in {"CONTENT_CHANGED", "SOURCE_UNAVAILABLE"}]
            if notify and physical:
                from .common import digest
                k = "provenance-" + digest([mid, physical])[:32]
                def act():
                    affected, recipients = self._affected_recipients(mid)
                    m = self._msg(mid)
                    r = self._insert("system", "system", {"kind": "correction", "title": "Provenance requires review",
                        "body": dumps(physical), "scopes": m["scopes"],
                        "metadata": {"affected_root": mid, "affected_count": len(affected)}, "claim": "REVIEW"},
                        force_to={a: "evidence or dependency changed" for a in recipients}, internal=True)
                    self._invalidate(mid, r["id"], "PROVENANCE_CHANGED")
                    return r
                notice = self.idempotent("system", k, "provenance", {"id": mid, "problems": physical}, act)
            return {"warnings": problems, "notice": notice}

    def hot_select(self, session: str | None, mid: str, note: str) -> dict[str, Any]:
        note = text(note, "HOT rationale", 600)
        with self.tx():
            self.enabled("hot")
            actor = self.actor(session) if session else "user"
            require(actor == self.config["hot"]["maintainer"], "not the configured HOT editor; this is not research authority")
            m = self._msg(mid)
            require(m["lifecycle"] == "stored" and m["kind"] != "note", "HOT cannot automatically promote user advice")
            require(not self._provenance(mid), "HOT source needs review")
            n = self.db.execute("SELECT count(*) FROM hot WHERE message<>?", (mid,)).fetchone()[0]
            require(n < self.policy["hot_limit"], "HOT budget full; remove an old item first")
            self.db.execute("INSERT OR REPLACE INTO hot VALUES(?,?,?,?)", (mid, actor, note, self.now()))
            self.event("hot.selected", actor, mid, {})
            return {"id": mid, "not_certified": True}

    def hot_remove(self, session: str | None, mid: str) -> dict[str, Any]:
        with self.tx():
            actor = self.actor(session) if session else "user"
            require(actor == self.config["hot"]["maintainer"], "not HOT editor")
            self.db.execute("DELETE FROM hot WHERE message=?", (mid,))
            self.event("hot.removed", actor, mid, {})
            return {"removed": mid, "evidence_preserved": True}

    def hot_view(self, session: str | None = None) -> list[dict[str, Any]]:
        aid = self.actor(session) if session else None
        items = []
        if not self.config["modules"]["hot"]:
            return items
        for h in self.db.execute("SELECT * FROM hot ORDER BY reviewed_at DESC"):
            m = self._msg(h["message"])
            if self.now() - h["reviewed_at"] > self.policy["hot_ttl_seconds"] or m["lifecycle"] != "stored":
                continue
            if self._provenance(m["id"]):
                continue
            if aid:
                d = self.db.execute("SELECT * FROM deliveries WHERE message=? AND agent=?", (m["id"], aid)).fetchone()
                if self.admission(aid, m, d)["state"] != "eligible":
                    continue
                if not d and not set(self._work(aid)["scopes"]) & set(m["scopes"]):
                    continue
            items.append({"id": m["id"], "title": m["title"], "summary": m["summary"], "sender": m["sender"],
                          "claim": m["claim"], "scopes": m["scopes"], "evidence": m["evidence"], "editor_note": h["note"]})
        return items
