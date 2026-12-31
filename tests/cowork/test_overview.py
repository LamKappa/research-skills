"""Outcome proxies remain bounded observations, never research certification."""
import copy
from contextlib import redirect_stdout
import io
import json
import sqlite3
from unittest.mock import patch

from helpers import ProjectCase
from cowork_next.cli import main
from cowork_next.common import CoworkError
from cowork_next.engine import Engine
from cowork_next.output import response_chars
from test_field_legacy import LEGACY_SCHEMA


class OverviewTests(ProjectCase):
    def reuse_fixture(self):
        source = self.publish(to={"b": "useful source", "d": "independent review"})["id"]
        self.e.sync("s-b")
        self.e.open_message("s-b", source)
        self.e.handle("s-b", source, "incorporated", "Used in a current argument")
        output = self.publish("b", depends_on=[source], to={"a": "derived result"})["id"]
        self.e.open_message("s-a", output)
        self.e.use("s-b", source, "first-scope")
        self.e.use("s-b", source, "second-scope")
        self.e.use("s-b", source, "second-scope")
        self.e.use("s-a", source, "own-scope")
        return source, output

    def mark_imported(self, mid):
        self.e.db.executescript(LEGACY_SCHEMA)
        self.e.db.execute("INSERT INTO meta VALUES('migration','v3-migration-1')")
        self.e.db.execute("INSERT INTO legacy_v3_import VALUES(?,?,?,?,?,?,?,?)",
                          ("v3", "0" * 64, "1" * 64, self.e.project_id, str(self.root),
                           str(self.root), "v3-migration-1", self.clock()))
        self.e.db.execute("INSERT INTO legacy_v3_messages VALUES(?,?,?,?,?,?,?,?,?)",
                          (mid, "m-old-source", "PROVED", "discovery", "old-version", None, 0, 0, "{}"))
        self.e._validate_legacy_shape()

    def answer(self, rid, target="d", action="answer", **kwargs):
        self.e.open_message("s-" + target, rid)
        return self.e.respond("s-" + target, self.key(), rid, action, "A substantive response", **kwargs)

    def test_distinct_relations_are_counted_without_implying_a_funnel(self):
        self.reuse_fixture()
        report = self.e.overview()
        self.assertEqual(report["messages"]["total"], 2)
        self.assertEqual(report["messages"]["by_kind"]["discovery"], 2)
        self.assertEqual(report["deliveries"]["total"], 3)
        self.assertEqual(report["deliveries"]["index_presented"], 1)
        self.assertEqual(report["deliveries"]["body_delivered"], 2)
        self.assertEqual(report["deliveries"]["handled"], 1)
        self.assertEqual(report["deliveries"]["by_disposition"]["incorporated"], 1)
        self.assertEqual(report["deliveries"]["by_disposition"]["unset"], 2)
        self.assertEqual(report["current_use"], {"registrations": 3, "source_messages": 1,
                                                "consumer_source_pairs": 2, "cross_agent_pairs": 1})
        self.assertEqual(report["cross_agent_dependencies"],
                         {"edges": 1, "source_messages": 1, "output_messages": 1})
        self.assertIn("Not a funnel", report["semantics"]["independent_counts"])

    def test_current_use_is_not_reconstructed_from_historical_events(self):
        source, _ = self.reuse_fixture()
        events = self.e.db.execute("SELECT count(*) FROM events WHERE kind='dependency.used'").fetchone()[0]
        self.assertEqual(events, 4)
        self.e.db.execute("DELETE FROM usages WHERE agent='b' AND message=?", (source,))
        report = self.e.overview()
        self.assertEqual(report["current_use"]["registrations"], 1)
        self.assertEqual(report["current_use"]["cross_agent_pairs"], 0)
        self.assertEqual(report["cross_agent_dependencies"]["edges"], 1)
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM events WHERE kind='dependency.used'").fetchone()[0], events)

    def test_agent_filters_have_explicit_distinct_directions(self):
        self.reuse_fixture()
        a, b, d = (self.e.overview(agent=aid) for aid in ("a", "b", "d"))
        self.assertEqual([x["messages"]["total"] for x in (a, b, d)], [1, 1, 0])
        self.assertEqual([x["deliveries"]["total"] for x in (a, b, d)], [1, 1, 1])
        self.assertEqual([x["current_use"]["registrations"] for x in (a, b, d)], [1, 2, 0])
        self.assertEqual([x["cross_agent_dependencies"]["edges"] for x in (a, b, d)], [0, 1, 0])
        self.assertEqual(b["scope"]["agent_filters"]["messages"], "sender")
        self.assertEqual(b["scope"]["agent_filters"]["deliveries"], "recipient")
        self.assertEqual(b["scope"]["agent_filters"]["current_use"], "consumer")
        self.assertEqual(b["scope"]["agent_filters"]["requests"], "target or any waiter")
        self.e.db.execute("UPDATE agents SET active=0 WHERE id='b'")
        self.assertEqual(self.e.overview(agent="b")["messages"]["total"], 1)

    def test_native_is_default_and_dependency_cohort_follows_output(self):
        source, _ = self.reuse_fixture()
        self.mark_imported(source)
        native, legacy, combined = (self.e.overview(cohort=c) for c in ("native", "legacy", "all"))
        self.assertEqual(self.e.overview(), native)
        self.assertEqual([x["messages"]["total"] for x in (native, legacy, combined)], [1, 1, 2])
        self.assertEqual([x["deliveries"]["total"] for x in (native, legacy, combined)], [1, 2, 3])
        self.assertEqual([x["current_use"]["registrations"] for x in (native, legacy, combined)], [0, 3, 3])
        self.assertEqual([x["cross_agent_dependencies"]["edges"] for x in (native, legacy, combined)], [1, 0, 1])

    def test_empty_project_and_absent_legacy_tables_are_complete_zero_summaries(self):
        report = self.e.overview(cohort="legacy")
        self.assertEqual(report["messages"]["total"], 0)
        self.assertEqual(report["deliveries"]["body_delivered"], 0)
        self.assertEqual(report["current_use"]["registrations"], 0)
        self.assertEqual(report["requests"]["total"], 0)
        self.assertEqual(report["open_request_sample"]["omitted"], 0)
        self.assertEqual(report["open_request_sample"]["items"], [])
        self.assertEqual(list(self.e.db.execute("SELECT name FROM sqlite_master WHERE name GLOB 'legacy_v3_*'")), [])

    def test_cross_agent_dependencies_include_answers_but_exclude_user_notes(self):
        source = self.publish(to={"b": "source for the requested result"})["id"]
        note = self.note(target="b")["id"]
        self.publish("b", depends_on=[source, note], to={"a": "derived result"})
        request = self.request(target="b")["id"]
        self.answer(request, target="b", depends_on=[source, note])
        report = self.e.overview()
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM dependencies").fetchone()[0], 4)
        self.assertEqual(report["cross_agent_dependencies"],
                         {"edges": 2, "source_messages": 1, "output_messages": 2})
        self.assertEqual(report["current_use"]["registrations"], 0)

    def test_requests_distinguish_resolution_cancellation_waiters_and_deferrals(self):
        resolved = self.request()["id"]
        answer = self.answer(resolved)["reply"]
        self.e.open_message("s-a", answer)
        self.e.resolve("s-a", resolved, "The dependency is satisfied")
        cancelled = self.request(author="b")["id"]
        self.e.cancel_request("s-b", cancelled, "This route was abandoned")
        declined = self.request(author="c")["id"]
        self.answer(declined, action="decline")
        accepted = self.request(target="b")["id"]
        self.answer(accepted, target="b", action="accept")
        self.e.followup("s-a", self.key(), accepted, "Additional parameters for the same request")
        awaiting = self.request()["id"]
        self.answer(awaiting)
        deferred = self.request(author="b")["id"]
        self.answer(deferred, action="defer", defer_seconds=600)
        needs_info = self.request(author="b")["id"]
        self.answer(needs_info, action="defer", defer_seconds=600)
        self.answer(needs_info, action="need_more")
        proposed = self.request(author="c", request_key="shared-question")["id"]
        self.assertEqual(self.request(author="a", request_key="shared-question")["id"], proposed)
        report = self.e.overview()
        counts = report["requests"]
        self.assertEqual(counts["total"], 8)
        self.assertEqual(counts["by_state"], {"proposed": 1, "accepted": 1, "deferred": 1,
                         "needs_information": 1, "response_proposed": 1, "resolved": 1,
                         "declined": 1, "cancelled": 1, "other": 0})
        self.assertEqual(counts["open"], 5)
        self.assertEqual(counts["awaiting_confirmation"], 1)
        self.assertEqual(counts["deferred"], 1)
        self.assertEqual(counts["active_deferrals"], 2)
        self.assertEqual(counts["open_request_waiters"], 6)
        self.assertEqual(report["messages"]["by_kind"]["request"], 9)
        self.assertEqual({x["id"] for x in report["open_request_sample"]["items"]},
                         {accepted, awaiting, deferred, needs_info, proposed})
        for item in report["open_request_sample"]["items"]:
            self.assertEqual(set(item), {"id", "state"})
        a = self.e.overview(agent="a")["requests"]
        self.assertEqual((a["total"], a["open"], a["open_request_waiters"]), (4, 3, 4))
        self.clock.step(601)
        self.assertEqual(self.e.overview()["requests"]["active_deferrals"], 0)
        self.assertEqual(self.e.overview()["requests"]["deferred"], 1)

    def test_budget_covers_envelope_indentation_newline_and_explicit_sample_omission(self):
        for _ in range(12):
            self.request()
        before = tuple(self.e.db.iterdump())
        complete = self.e.overview()
        self.assertLessEqual(response_chars(self.e, complete), 6000)
        self.assertEqual(complete["open_request_sample"]["shown"], 5)
        self.assertEqual(complete["open_request_sample"]["omitted"], 7)
        self.assertEqual(complete["requests"]["total"], 12)
        size = len(json.dumps(self.e.envelope(complete), ensure_ascii=False, indent=2) + "\n")
        self.assertEqual(response_chars(self.e, complete), size)
        self.assertEqual(self.e.overview(budget=size), complete)
        smaller = self.e.overview(budget=size - 1)
        self.assertLess(smaller["open_request_sample"]["shown"], 5)
        self.assertEqual(smaller["open_request_sample"]["shown"] + smaller["open_request_sample"]["omitted"], 12)
        minimal = copy.deepcopy(complete)
        minimal["open_request_sample"].update(items=[], shown=0, omitted=12)
        minimum = response_chars(self.e, minimal)
        self.assertEqual(self.e.overview(budget=minimum), minimal)
        with self.assertRaisesRegex(CoworkError, "increase --budget"):
            self.e.overview(budget=minimum - 1)
        self.assertEqual(before, tuple(self.e.db.iterdump()))

    def test_readonly_observer_needs_no_session_and_loads_no_private_content(self):
        sentinel = "PRIVATE_RESEARCH_TEXT"
        self.publish(body=sentinel * 2000, summary=sentinel, title=sentinel)
        self.request(question=sentinel * 100, criteria=sentinel, blocker=sentinel)
        before = tuple(self.e.db.iterdump())
        reads = []
        private_columns = {"body", "summary", "title", "scopes", "tags", "metadata", "evidence",
                           "criteria", "blocker", "note", "data", "text", "snapshot"}

        def authorize(operation, table, column, database, trigger):
            if operation == sqlite3.SQLITE_READ:
                reads.append((table, column))
                if table in {"messages", "requests", "deliveries", "events", "batches", "hook_observations"} and column in private_columns:
                    return sqlite3.SQLITE_DENY
                if table == "hook_observations":
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            reader.db.set_authorizer(authorize)
            with patch.object(reader, "actor", side_effect=AssertionError("observer has no actor")), \
                 patch.object(reader, "_msg", side_effect=AssertionError("do not hydrate a message")), \
                 patch.object(reader, "admission", side_effect=AssertionError("no routing expansion")):
                report = reader.overview()
            reader.db.set_authorizer(None)
        self.assertNotIn(sentinel, json.dumps(report))
        self.assertNotIn("hooks", report)
        self.assertNotIn("body", {column for table, column in reads if table == "messages"})
        self.assertEqual(before, tuple(self.e.db.iterdump()))

    def test_snapshot_highwater_archives_and_caller_transaction_are_preserved(self):
        mid = self.publish()["id"]
        expected = self.e.db.execute("SELECT seq,created FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        self.e.db.execute("BEGIN")
        try:
            self.e.db.execute("UPDATE messages SET lifecycle='archived' WHERE id=?", (mid,))
            report = self.e.overview()
            self.assertTrue(self.e.db.in_transaction)
            self.assertEqual(report["messages"]["archived"], 1)
            self.assertTrue(report["scope"]["archived_included"])
            self.assertEqual(report["snapshot"], {"observed_at": self.clock(),
                "event_high_watermark": expected["seq"], "last_event_at": expected["created"]})
        finally:
            self.e.db.rollback()
        self.assertEqual(self.e.overview()["messages"]["archived"], 0)

    def test_invalid_arguments_never_mutate_state(self):
        before = tuple(self.e.db.iterdump())
        for options in ({"cohort": "recent"}, {"cohort": []}, {"agent": "unknown"},
                        {"agent": "../unsafe"}, {"budget": 999}, {"budget": 128001},
                        {"budget": True}, {"budget": 6000.0}):
            with self.subTest(options=options), self.assertRaises(CoworkError):
                self.e.overview(**options)
        self.assertEqual(before, tuple(self.e.db.iterdump()))

    def test_cli_uses_readonly_overview_without_a_session(self):
        self.request()
        before = tuple(self.e.db.iterdump())
        output = io.StringIO()
        with redirect_stdout(output):
            status = main(["--root", str(self.root), "overview", "--agent", "d", "--budget", "6000"])
        self.assertEqual(status, 0)
        self.assertLessEqual(len(output.getvalue()), 6000)
        envelope = json.loads(output.getvalue())
        self.assertEqual(envelope["result"]["scope"]["agent"], "d")
        self.assertEqual(envelope["result"]["requests"]["open"], 1)
        self.assertEqual(before, tuple(self.e.db.iterdump()))
