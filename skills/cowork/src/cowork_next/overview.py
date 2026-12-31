"""Bounded, read-only summaries of recorded collaboration state.

Counts describe different relations, not stages in a conversion funnel. In
particular a direct body read need not have an earlier index presentation, and
current usage registrations are not historical or independently verified gains.
"""
from __future__ import annotations

from typing import Any

from .common import bounded_int, ident, require
from .output import require_response_budget, response_chars


MESSAGE_KINDS = ("discovery", "request", "reply", "correction", "note")
DISPOSITIONS = ("adopted", "considered", "deferred", "not_relevant", "incorporated",
                "legacy_handled", "legacy_irrelevant")
REQUEST_STATES = ("proposed", "accepted", "deferred", "needs_information",
                  "response_proposed", "resolved", "declined", "cancelled")
CLOSED_REQUEST_STATES = "'resolved','declined','cancelled'"
REQUEST_SAMPLE_LIMIT = 5


class Overview:
    def overview(self, *, agent: str | None = None, cohort: str = "native",
                 budget: int = 6000) -> dict[str, Any]:
        """Return complete aggregates plus an explicitly limited request sample.

        There is no session, receipt, subscription, or presentation side effect.
        All aggregates share one read transaction. Only the sample may shrink to
        fit the serialized CLI envelope; a smaller-than-summary budget fails.
        """
        require(isinstance(cohort, str) and cohort in {"native", "legacy", "all"},
                "cohort must be native, legacy, or all")
        bounded_int(budget, "budget", 1000, 128000)
        if agent is not None:
            ident(agent, "agent", 64)
        with self._view_snapshot():
            if agent is not None:
                # Historical activity remains inspectable after deactivation.
                require(self.db.execute("SELECT 1 FROM agents WHERE id=?", (agent,)).fetchone(),
                        f"unknown agent: {agent}")
            has_legacy = self._has_v3()
            observed_at = self.now()
            last_event = self.db.execute("SELECT seq,created FROM events ORDER BY seq DESC LIMIT 1").fetchone()

            def cohort_sql(alias: str) -> str:
                if cohort == "all":
                    return "1"
                if not has_legacy:
                    return "1" if cohort == "native" else "0"
                imported = f"EXISTS(SELECT 1 FROM legacy_v3_messages legacy WHERE legacy.message={alias}.id)"
                return "NOT " + imported if cohort == "native" else imported

            def filtered(expression: str) -> tuple[str, tuple[str, ...]]:
                return (f" AND {expression}=?", (agent,)) if agent is not None else ("", ())

            def groups(sql: str, parameters: tuple[str, ...], known: tuple[str, ...],
                       *, unset: str | None = None) -> dict[str, int]:
                counts = dict.fromkeys(known, 0)
                if unset is not None:
                    counts[unset] = 0
                counts["other"] = 0
                for label, count in self.db.execute(sql, parameters):
                    key = unset if label is None and unset is not None else label
                    counts[key if key in counts else "other"] += count
                return counts

            suffix, parameters = filtered("m.sender")
            message_from = f"FROM messages m WHERE {cohort_sql('m')}{suffix}"
            messages = dict(self.db.execute(f"""SELECT count(*) total,
                COALESCE(sum(m.lifecycle='archived'),0) archived {message_from}""", parameters).fetchone())
            messages["by_kind"] = groups(f"SELECT m.kind,count(*) {message_from} GROUP BY m.kind",
                                         parameters, MESSAGE_KINDS)

            suffix, parameters = filtered("d.agent")
            delivery_from = f"FROM deliveries d JOIN messages m ON m.id=d.message WHERE {cohort_sql('m')}{suffix}"
            deliveries = dict(self.db.execute(f"""SELECT count(*) total,
                COALESCE(sum(d.emissions>0),0) index_presented,
                COALESCE(sum(d.read_at IS NOT NULL),0) body_delivered,
                COALESCE(sum(d.handled_at IS NOT NULL),0) handled
                {delivery_from}""", parameters).fetchone())
            deliveries["by_disposition"] = groups(
                f"SELECT d.disposition,count(*) {delivery_from} GROUP BY d.disposition",
                parameters, DISPOSITIONS, unset="unset")

            suffix, parameters = filtered("u.agent")
            usage_from = f"FROM usages u JOIN messages m ON m.id=u.message WHERE {cohort_sql('m')}{suffix}"
            current_use = dict(self.db.execute(f"""SELECT count(*) registrations,
                count(DISTINCT u.message) source_messages {usage_from}""", parameters).fetchone())
            usage_pairs = f"SELECT u.agent,u.message,m.sender,m.sender_kind {usage_from} GROUP BY u.agent,u.message"
            current_use.update(dict(self.db.execute(f"""SELECT count(*) consumer_source_pairs,
                COALESCE(sum(sender_kind='agent' AND agent<>sender),0) cross_agent_pairs
                FROM ({usage_pairs})""", parameters).fetchone()))

            suffix, parameters = filtered("child.sender")
            dependency_from = f"""FROM dependencies dependency
                JOIN messages child ON child.id=dependency.child
                JOIN messages source ON source.id=dependency.parent
                WHERE child.sender_kind='agent' AND source.sender_kind='agent'
                    AND child.sender<>source.sender AND {cohort_sql('child')}{suffix}"""
            dependencies = dict(self.db.execute(f"""SELECT count(*) edges,
                count(DISTINCT dependency.parent) source_messages,
                count(DISTINCT dependency.child) output_messages {dependency_from}""", parameters).fetchone())

            request_filter = ""
            parameters = ()
            if agent is not None:
                request_filter = " AND (r.target=? OR EXISTS(SELECT 1 FROM request_waiters participant WHERE participant.request=r.id AND participant.agent=?))"
                parameters = (agent, agent)
            request_from = f"FROM requests r JOIN messages m ON m.id=r.id WHERE {cohort_sql('m')}{request_filter}"
            states = groups(f"SELECT r.state,count(*) {request_from} GROUP BY r.state",
                            parameters, REQUEST_STATES)
            requests = {"total": sum(states.values()), "by_state": states,
                        "open": sum(count for state, count in states.items()
                                    if state not in {"resolved", "declined", "cancelled"}),
                        "awaiting_confirmation": states["response_proposed"],
                        "deferred": states["deferred"]}
            requests["active_deferrals"] = self.db.execute(
                f"SELECT count(*) {request_from} AND r.state NOT IN({CLOSED_REQUEST_STATES}) AND r.defer_until>?",
                (*parameters, observed_at)).fetchone()[0]
            requests["open_request_waiters"] = self.db.execute(
                f"""SELECT count(*) FROM request_waiters waiter JOIN requests r ON r.id=waiter.request
                    JOIN messages m ON m.id=r.id WHERE {cohort_sql('m')}{request_filter}
                    AND r.state NOT IN({CLOSED_REQUEST_STATES}) AND waiter.resolved_at IS NULL""",
                parameters).fetchone()[0]
            sample = [dict(row) for row in self.db.execute(
                f"""SELECT r.id,r.state {request_from} AND r.state NOT IN({CLOSED_REQUEST_STATES})
                    ORDER BY r.updated,r.id LIMIT ?""", (*parameters, REQUEST_SAMPLE_LIMIT))]

            result = {
                "overview_schema": 1,
                "snapshot": {"observed_at": observed_at,
                             "event_high_watermark": last_event["seq"] if last_event else 0,
                             "last_event_at": last_event["created"] if last_event else None},
                "scope": {
                    "agent": agent, "cohort": cohort, "archived_included": True,
                    "cohort_basis": "Message import membership; dependency cohort follows its output message.",
                    "agent_filters": {"messages": "sender", "deliveries": "recipient",
                                      "current_use": "consumer", "cross_agent_dependencies": "output sender",
                                      "requests": "target or any waiter", "request_waiters": "all waiters of included requests"},
                },
                "messages": messages,
                "deliveries": deliveries,
                "current_use": current_use,
                "cross_agent_dependencies": dependencies,
                "requests": requests,
                "open_request_sample": {
                    "items": sample, "total": requests["open"], "shown": len(sample),
                    "omitted": requests["open"] - len(sample),
                    "selection": "Oldest update first; at most 5 IDs, not a paginated request list.",
                    "details": "request-status --id ID",
                },
                "semantics": {
                    "counts": "Complete current-snapshot aggregates; only the request ID sample may be omitted.",
                    "delivery_unit": "Unique message-recipient pairs; index_presented means recorded emissions > 0.",
                    "independent_counts": "Not a funnel: direct body delivery can precede any index presentation.",
                    "evidence": "Body delivered is not understood; handled is a declaration, not acceptance or resolution.",
                    "use_unit": "Current (consumer, source, scope) registrations; pairs deduplicate scope. No historical gain is inferred.",
                    "dependencies": "Published cross-agent source links, including answers; not current usage registrations.",
                    "limits": "No correctness, causal research benefit, efficiency, online presence or progress is inferred from these counts.",
                    "timestamps": "observed_at is this read; last_event_at is not an export capture time.",
                },
            }
            while result["open_request_sample"]["items"] and response_chars(self, result) > budget:
                result["open_request_sample"]["items"].pop()
                result["open_request_sample"]["shown"] -= 1
                result["open_request_sample"]["omitted"] += 1
            require_response_budget(self, result, budget)
            return result
