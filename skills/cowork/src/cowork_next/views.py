"""Read-only, bounded list pages for CLI consumers.

The older Python list methods retain their original shapes. Cursors are stateless
and bind the ordered, complete metadata result set, so a changed snapshot requires
restarting instead of silently skipping or duplicating records. A budget change is
allowed on continuation because it changes page capacity, not the query.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
from contextlib import contextmanager
import json
import re
from typing import Any, Iterator

from .common import CoworkError, bounded_int, digest, dumps, ident, loads, require, tokens
from .output import response_chars, require_response_budget


class Views:
    @contextmanager
    def _view_snapshot(self) -> Iterator[None]:
        # BEGIN, rather than the write-oriented Store.tx(), also works on the
        # read-only CLI connection. Never end a transaction owned by our caller.
        owned = not self.db.in_transaction
        if owned:
            self.db.execute("BEGIN")
        try:
            self.refresh_config()
            yield
        finally:
            if owned:
                self.db.rollback()

    @staticmethod
    def _view_options(view: str, budget: int) -> None:
        require(view in ("summary", "full"), "view must be summary or full")
        bounded_int(budget, "budget", 1000, 128000)

    @staticmethod
    def _view_cursor(query: str, snapshot: str, offset: int) -> str:
        data = dumps({"v": 1, "q": query, "s": snapshot, "o": offset}).encode("utf-8")
        return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")

    @staticmethod
    def _view_offset(cursor: str | None, query: str, snapshot: str, total: int) -> int:
        if cursor is None:
            return 0
        restart = "invalid or expired cursor; restart from the first page without --cursor"
        require(isinstance(cursor, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,1024}", cursor), restart)
        try:
            data = json.loads(base64.b64decode(cursor + "=" * (-len(cursor) % 4),
                                              altchars=b"-_", validate=True).decode("utf-8"))
        except (ValueError, UnicodeError, binascii.Error) as exc:
            raise CoworkError(restart) from exc
        require(isinstance(data, dict) and set(data) == {"v", "q", "s", "o"}, restart)
        require(type(data["v"]) is int and data["v"] == 1 and data["q"] == query
                and data["s"] == snapshot and type(data["o"]) is int
                and 0 < data["o"] < total, restart)
        return data["o"]

    @staticmethod
    def _preview_text(value: str, limit: int, path: str, truncated: list[str]) -> str:
        if len(value) > limit:
            truncated.append(path)
            return value[:limit] + "…"
        return value

    @staticmethod
    def _preview_list(value: list[Any], limit: int, path: str, truncated: list[str]) -> list[Any]:
        if len(value) > limit:
            truncated.append(path)
        return value[:limit]

    def _focus_preview(self, focus: dict[str, Any] | None, truncated: list[str]) -> dict[str, Any] | None:
        if focus is None:
            return None
        result = {key: focus[key] for key in ("rev", "mode", "task", "review_at")}
        result["phase"] = self._preview_text(focus["phase"], 120, "focus.phase", truncated)
        if "effective_mode" in focus:
            result["effective_mode"] = focus["effective_mode"]
        return result

    def _list_preview(self, item: dict[str, Any]) -> dict[str, Any]:
        """Project explicit previews; full pages do not call this function."""
        truncated: list[str] = []
        kind = item["type"]
        if kind in {"queue", "usage"}:
            return dict(item)
        if kind == "agent":
            work = item["work"]
            result = {"type": kind, "id": item["id"],
                      "role": self._preview_text(item["role"], 160, "role", truncated),
                      "rev": item["rev"],
                      "work": {key: self._preview_list(work[key], 2, "work." + key, truncated)
                               for key in ("scopes", "needs", "offers", "questions")},
                      "focus": self._focus_preview(item["focus"], truncated),
                      "possibly_stale": item["possibly_stale"]}
            result["work"]["summary"] = self._preview_text(work["summary"], 240, "work.summary", truncated)
        elif kind == "peer_offer":
            result = {"type": kind, "agent": item["agent"],
                      "offers": self._preview_list(item["offers"], 2, "offers", truncated),
                      "focus": self._focus_preview(item["focus"], truncated),
                      "possibly_stale": item["possibly_stale"]}
        else:
            result = {"type": kind, "id": item["id"],
                      "title": self._preview_text(item["title"], 120, "title", truncated),
                      "summary": self._preview_text(item["summary"], 240, "summary", truncated),
                      "scopes": self._preview_list(item["scopes"], 2, "scopes", truncated),
                      "claim": item["claim"]}
            if kind == "hot":
                result["sender"] = item["sender"]
                result["evidence_count"] = len(item["evidence"])
                result["editor_note"] = self._preview_text(item["editor_note"], 160, "editor_note", truncated)
            else:
                result["interpretation"] = item["interpretation"]
        result["preview"] = True
        result["truncated_fields"] = truncated
        return result

    def _list_snapshot(self, items: list[dict[str, Any]]) -> str:
        # Match digest({"config_rev": ..., "items": items}) byte for byte while
        # serializing at most one metadata item at a time. Full hidden text still
        # participates, so summary truncation cannot hide a changed snapshot.
        result = hashlib.sha256()
        result.update(b'{"config_rev":')
        result.update(dumps(self.config_rev).encode("utf-8"))
        result.update(b',"items":[')
        for index, item in enumerate(items):
            if index:
                result.update(b',')
            result.update(dumps(item).encode("utf-8"))
        result.update(b']}')
        return result.hexdigest()

    def _list_page(self, kind: str, items: list[dict[str, Any]], query: dict[str, Any],
                   view: str, cursor: str | None, budget: int) -> dict[str, Any]:
        query_hash = digest({"project": self.project_id, "kind": kind, "view": view, **query})
        snapshot = self._list_snapshot(items)
        start = self._view_offset(cursor, query_hash, snapshot, len(items))

        def project(index: int) -> dict[str, Any]:
            return items[index] if view == "full" else self._list_preview(items[index])

        def build(entries: list[dict[str, Any]], end: int, *, complete: bool = False) -> dict[str, Any]:
            more = not complete and end < len(items)
            result = {"kind": kind, "view": view, "items": list(entries),
                      "total": len(items), "has_more": more,
                      "next_cursor": self._view_cursor(query_hash, snapshot, end) if more else None}
            if kind == "discover":
                result["not_a_task_assignment"] = True
            elif kind == "queue":
                result["semantics"] = ("Delivery counts are message indices, not tasks. Capacity includes deferred work; "
                                       "it is not current presentation eligibility. Historical deliveries are separate.")
            return result

        if start == len(items):
            result = build([], start)
            require_response_budget(self, result, budget)
            return result

        # Each item is atomic; only construct previews for the page being read.
        # Keep the last fitting result independent of the growing candidate.
        entries: list[dict[str, Any]] = []
        result = None
        for end in range(start + 1, len(items) + 1):
            entries.append(project(end - 1))
            candidate = build(entries, end)
            size = response_chars(self, candidate)
            if size > budget:
                if end < len(items):
                    # Removing the continuation token can make a complete tail
                    # fit even when a partial page does not. This is only a
                    # lower bound, never an output: every remaining item costs
                    # at least one character. Avoid materializing an impossible
                    # complete remainder merely to discover it is too large.
                    lower_bound = response_chars(self, build(entries, end, complete=True))
                    if lower_bound + len(items) - end <= budget:
                        complete = build(entries + [project(i) for i in range(end, len(items))],
                                         len(items), complete=True)
                        if response_chars(self, complete) <= budget:
                            return complete
                if result is None:
                    raise CoworkError(f"first remaining item needs {size} characters including the JSON envelope; "
                                      f"budget is {budget}; increase --budget (maximum 128000) "
                                      "or use --view summary")
                break
            result = candidate
        assert result is not None
        return result

    def team_page(self, agent: str | None = None, scope: str | None = None, *,
                  view: str = "summary", cursor: str | None = None, budget: int = 6000) -> dict[str, Any]:
        self._view_options(view, budget)
        if agent is not None:
            ident(agent, "agent", 64)
        if scope is not None:
            ident(scope, "scope")
        with self._view_snapshot():
            items = [{"type": "agent", **item} for item in self.team()
                     if (agent is None or item["id"] == agent)
                     and (scope is None or scope in item["work"]["scopes"])]
            return self._list_page("team", items, {"agent": agent, "scope": scope}, view, cursor, budget)

    def hot_page(self, session: str | None = None, *, view: str = "summary",
                 cursor: str | None = None, budget: int = 6000) -> dict[str, Any]:
        self._view_options(view, budget)
        with self._view_snapshot():
            actor = self.actor(session) if session is not None else None
            # Reuse admission and provenance decisions from the established API.
            # A secondary key makes ties deterministic across independent reads.
            order = {row["message"]: i for i, row in enumerate(self.db.execute(
                "SELECT message FROM hot ORDER BY reviewed_at DESC,message"))}
            items = [{"type": "hot", **item} for item in self.hot_view(session)]
            items.sort(key=lambda item: order[item["id"]])
            return self._list_page("hot", items, {"session": session, "actor": actor}, view, cursor, budget)

    def discover_page(self, session: str, tags: list[str], *, view: str = "summary",
                      cursor: str | None = None, budget: int = 6000) -> dict[str, Any]:
        self._view_options(view, budget)
        normalized = tokens(tags, "discovery tags")
        wanted = set(normalized)
        with self._view_snapshot():
            actor = self.actor(session)
            items = []
            for peer in self.team():
                overlap = wanted & set(peer["work"]["offers"])
                if peer["id"] != actor and overlap and self._peer_allowed(actor, peer["id"]):
                    items.append({"type": "peer_offer", "agent": peer["id"], "offers": sorted(overlap),
                                  "focus": peer["focus"], "possibly_stale": peer["possibly_stale"]})
            # Filter before loading metadata into Python. Still include every
            # match in the snapshot; do not inherit discover()'s ten-item cap.
            if normalized:
                placeholders = ",".join("?" for _ in normalized)
                rows = self.db.execute(f"""SELECT id,title,summary,scopes,tags,claim FROM messages
                    WHERE lifecycle='stored' AND kind='discovery'
                        AND EXISTS(SELECT 1 FROM json_each(messages.tags) AS tag
                                   WHERE tag.value IN ({placeholders}))
                    ORDER BY seq DESC""", normalized)
                for row in rows:
                    items.append({"type": "discovery", "id": row["id"], "title": row["title"],
                                  "summary": row["summary"], "scopes": loads(row["scopes"]),
                                  "claim": row["claim"],
                                  "interpretation": "candidate only; recheck assumptions in your model"})
            return self._list_page("discover", items, {"session": session, "actor": actor, "tags": normalized},
                                   view, cursor, budget)

    def usage_page(self, *, agent: str, scope: str | None = None,
                   cursor: str | None = None, budget: int = 6000) -> dict[str, Any]:
        """List current use registrations without reading or revalidating sources."""
        self._view_options("summary", budget)
        if scope is not None:
            ident(scope, "usage scope")
        with self._view_snapshot():
            self.agent(agent)
            query = "SELECT agent,message,scope FROM usages WHERE agent=?"
            params = [agent]
            if scope is not None:
                query += " AND scope=?"
                params.append(scope)
            items = [{"type": "usage", **dict(row),
                      "metadata_hint": f"open --id {row['message']} --view metadata"}
                     for row in self.db.execute(query + " ORDER BY scope,message", params)]
            return self._list_page("uses", items, {"agent": agent, "scope": scope},
                                   "summary", cursor, budget)

    def queue_page(self, agent: str | None = None, *, cursor: str | None = None,
                   budget: int = 6000) -> dict[str, Any]:
        """Count receipts and request responsibilities without loading any message body."""
        self._view_options("summary", budget)
        with self._view_snapshot():
            if agent is not None:
                self.agent(agent)
            agents = [a["id"] for a in self.config["agents"] if agent is None or a["id"] == agent]
            legacy = self._has_v3()
            history = ("EXISTS(SELECT 1 FROM legacy_v3_deliveries l WHERE l.message=d.message AND l.agent=d.agent)"
                       if legacy else "0")
            items = []
            for aid in agents:
                counts = self.db.execute(f"""SELECT
                    COALESCE(sum(read_at IS NULL AND NOT ({history})),0) native_unread,
                    COALESCE(sum(handled_at IS NULL AND NOT ({history})),0) native_unhandled,
                    COALESCE(sum(read_at IS NOT NULL AND handled_at IS NULL AND NOT ({history})),0) native_read_unhandled,
                    COALESCE(sum(handled_at IS NULL AND ({history})),0) legacy_unhandled
                    FROM deliveries d WHERE agent=?""", (aid,)).fetchone()
                responsibilities = {r["state"]: r["n"] for r in self.db.execute("""SELECT state,count(*) n
                    FROM requests WHERE target=? AND state NOT IN('resolved','declined','cancelled') GROUP BY state""", (aid,))}
                requester = self.db.execute("""SELECT
                    COALESCE(sum(r.state='response_proposed'),0) awaiting_your_confirmation,
                    COALESCE(sum(r.state='needs_information'),0) requester_information_needed
                    FROM requests r JOIN request_waiters w ON w.request=r.id
                    WHERE w.agent=? AND w.resolved_at IS NULL""", (aid,)).fetchone()
                closed = self.db.execute("""SELECT count(*) FROM deliveries d JOIN messages m ON m.id=d.message
                    LEFT JOIN requests direct ON direct.id=m.id
                    LEFT JOIN requests followup ON followup.id=m.parent AND followup.target=d.agent
                        AND json_type(m.metadata,'$.followup_of')='text'
                        AND json_extract(m.metadata,'$.followup_of')=m.parent
                        AND EXISTS(SELECT 1 FROM messages original WHERE original.id=m.parent AND original.thread IS m.thread)
                    WHERE d.agent=? AND d.handled_at IS NULL AND m.kind='request'
                        AND COALESCE(direct.state,followup.state) IN('resolved','cancelled','declined')""", (aid,)).fetchone()[0]
                items.append({"type": "queue", "agent": aid, **dict(counts),
                    "closed_request_unhandled_indices": closed,
                    "capacity_count": self._pending_count(aid), "capacity_limit": self.policy["pending_limit"],
                    "open_invitations": responsibilities.get("proposed", 0),
                    "accepted_requests": responsibilities.get("accepted", 0),
                    "deferred_requests": responsibilities.get("deferred", 0),
                    "answered_waiting_peer": responsibilities.get("response_proposed", 0), **dict(requester)})
            return self._list_page("queue", items, {"agent": agent}, "summary", cursor, budget)
