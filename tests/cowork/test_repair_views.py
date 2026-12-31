import base64
from contextlib import redirect_stdout
import io
import json
from unittest.mock import patch

from helpers import ProjectCase
from cowork_next.cli import main
from cowork_next.common import CoworkError, dumps
from cowork_next.engine import Engine
from cowork_next.output import response_chars


class BoundedListViewTests(ProjectCase):
    def collect(self, call, *, budget=1600, **kwargs):
        items, pages, cursors = [], [], set()
        cursor = None
        for _ in range(200):
            page = call(cursor=cursor, budget=budget, **kwargs)
            actual = json.dumps(self.e.envelope(page), ensure_ascii=False, indent=2) + "\n"
            self.assertLessEqual(len(actual), budget)
            self.assertEqual(response_chars(self.e, page), len(actual))
            items.extend(page["items"])
            pages.append(page)
            self.assertEqual(page["has_more"], page["next_cursor"] is not None)
            cursor = page["next_cursor"]
            if cursor is None:
                return items, pages
            self.assertTrue(page["items"], "a continuation must make progress")
            self.assertNotIn(cursor, cursors)
            cursors.add(cursor)
        self.fail("pagination did not terminate")

    def test_team_pages_return_every_agent_once_with_complete_full_fields(self):
        expected = [{"type": "agent", **row} for row in self.e.team()]
        actual, pages = self.collect(self.e.team_page, view="full", budget=1300)
        self.assertEqual(actual, expected)
        self.assertGreater(len(pages), 1)
        self.assertEqual(len({row["id"] for row in actual}), 4)
        self.assertEqual({page["total"] for page in pages}, {4})

    def test_team_summary_marks_text_and_array_previews(self):
        summary = ('中文 "\\\n' * 140).strip()
        self.e.checkpoint("s-a", 1, {"summary": summary, "offers": ["a", "b", "c", "d"]})
        page = self.e.team_page(agent="a", budget=2200)
        item = page["items"][0]
        self.assertTrue(item["preview"])
        self.assertEqual(item["work"]["summary"], summary[:240] + "…")
        self.assertEqual(item["work"]["offers"], ["a", "b"])
        self.assertEqual(set(item["truncated_fields"]), {"work.summary", "work.offers"})
        full = self.e.team_page(agent="a", view="full", budget=6000)["items"][0]
        self.assertEqual(full["work"]["summary"], summary)
        self.assertEqual(full["work"]["offers"], ["a", "b", "c", "d"])
        self.assertNotIn("preview", full)

    def test_team_filters_do_not_change_underlying_python_api(self):
        page = self.e.team_page(scope="experimental", view="full")
        self.assertEqual([row["id"] for row in page["items"]], ["c", "d"])
        page = self.e.team_page(agent="d", scope="stable")
        self.assertEqual([row["id"] for row in page["items"]], ["d"])
        self.assertIsInstance(self.e.team(), list)
        self.assertEqual(len(self.e.team()), 4)

    def test_discover_paginates_more_than_ten_matches_and_peers_without_bodies(self):
        self.e.checkpoint("s-b", 1, {"offers": ["needle", "other"]})
        self.e.checkpoint("s-c", 1, {"offers": ["needle"]})
        ids = [self.publish(title=f"Result {i}", tags=["needle"], body="Private full body" * 500)["id"]
               for i in range(27)]
        self.publish(tags=["unrelated"])
        statements = []
        self.e.db.set_trace_callback(statements.append)
        try:
            with patch.object(self.e, "_msg", side_effect=AssertionError("must not hydrate messages")):
                items, pages = self.collect(self.e.discover_page, session="s-d", tags=["needle"],
                                            view="full", budget=1600)
        finally:
            self.e.db.set_trace_callback(None)
        self.assertEqual([row["agent"] for row in items if row["type"] == "peer_offer"], ["b", "c"])
        self.assertEqual([row["id"] for row in items if row["type"] == "discovery"], ids[::-1])
        self.assertEqual(len(items), 29)
        self.assertGreater(len(pages), 1)
        self.assertEqual({page["total"] for page in pages}, {29})
        scans = [sql for sql in statements if "FROM messages" in sql]
        self.assertTrue(scans)
        self.assertTrue(all("body" not in sql and "SELECT *" not in sql for sql in scans))
        # The legacy API remains source-compatible, including its original cap.
        self.assertEqual(len(self.e.discover("s-d", ["needle"])["candidates"]), 10)

    def test_cursors_bind_query_view_and_caller_but_allow_budget_changes(self):
        for i in range(8):
            self.publish(title=f"Result {i}", tags=["needle", "other"])
        first = self.e.discover_page("s-d", ["needle", "other"], budget=1500)
        cursor = first["next_cursor"]
        self.assertTrue(cursor)
        for arguments in ({"session": "s-b", "tags": ["needle", "other"]},
                          {"session": "s-d", "tags": ["needle"]},
                          {"session": "s-d", "tags": ["needle", "other"], "view": "full"}):
            with self.subTest(arguments=arguments), self.assertRaisesRegex(CoworkError, "first page"):
                self.e.discover_page(cursor=cursor, **arguments)
        with self.assertRaisesRegex(CoworkError, "first page"):
            self.e.hot_page("s-d", cursor=cursor)
        rest = self.e.discover_page("s-d", ["other", "needle", "needle"], cursor=cursor, budget=128000)
        self.assertEqual(len(first["items"]) + len(rest["items"]), 8)
        self.assertIsNone(rest["next_cursor"])

    def test_complete_tail_fits_when_first_remaining_item_with_cursor_does_not(self):
        for agent in "abc":
            self.e.checkpoint("s-" + agent, 1, {"offers": ["needle"]})
        self.protect(target="b")
        complete = self.e.discover_page("s-d", ["needle"], view="full", budget=128000)
        # The tail contains a long protected peer record followed by a small
        # offer. Finishing removes more cursor text than the small offer adds.
        expected_tail = {**complete, "items": complete["items"][1:]}
        budget = response_chars(self.e, expected_tail)
        self.assertGreaterEqual(budget, 1000)
        first = self.e.discover_page("s-d", ["needle"], view="full", budget=budget)
        self.assertEqual([item["agent"] for item in first["items"]], ["a"])
        self.assertTrue(first["next_cursor"])
        partial_tail = {**expected_tail, "items": expected_tail["items"][:1],
                        "has_more": True, "next_cursor": first["next_cursor"]}
        self.assertGreater(response_chars(self.e, partial_tail), budget)
        tail = self.e.discover_page("s-d", ["needle"], view="full", budget=budget,
                                    cursor=first["next_cursor"])
        self.assertEqual(tail, expected_tail)
        self.assertEqual([item["agent"] for item in tail["items"]], ["b", "c"])

    def test_team_cursor_rejects_filter_changes_and_new_revisions(self):
        first = self.e.team_page(budget=1300)
        cursor = first["next_cursor"]
        self.assertTrue(cursor)
        with self.assertRaisesRegex(CoworkError, "first page"):
            self.e.team_page(scope="stable", cursor=cursor)
        self.e.checkpoint("s-d", 1, {"summary": "new information"})
        with self.assertRaisesRegex(CoworkError, "first page"):
            self.e.team_page(cursor=cursor)

    def test_cursor_rejects_changes_hidden_by_summary_preview(self):
        ids = [self.publish(tags=["needle"], summary="x" * 300 + str(i))["id"] for i in range(6)]
        first = self.e.discover_page("s-d", ["needle"], budget=1600)
        self.assertTrue(first["next_cursor"])
        # Simulate a concurrent metadata repair whose visible preview is unchanged.
        self.e.db.execute("UPDATE messages SET summary=? WHERE id=?", ("x" * 300 + "changed", ids[0]))
        with self.assertRaisesRegex(CoworkError, "first page"):
            self.e.discover_page("s-d", ["needle"], cursor=first["next_cursor"])

    def test_cursor_rejects_insertions_instead_of_skipping_old_records(self):
        for i in range(5):
            self.publish(title=f"Old {i}", tags=["needle"])
        first = self.e.discover_page("s-d", ["needle"], budget=1400)
        self.assertTrue(first["next_cursor"])
        self.publish(title="New result", tags=["needle"])
        with self.assertRaisesRegex(CoworkError, "first page"):
            self.e.discover_page("s-d", ["needle"], cursor=first["next_cursor"])
        items, _ = self.collect(self.e.discover_page, session="s-d", tags=["needle"])
        self.assertEqual(len(items), 6)

    def test_full_oversized_first_item_fails_without_silent_structural_truncation(self):
        offers = [f"offer-{i}-" + "x" * 90 for i in range(32)]
        self.e.checkpoint("s-a", 1, {"summary": "z" * 1200, "offers": offers})
        before = tuple(self.e.db.iterdump())
        with self.assertRaisesRegex(CoworkError, "first remaining item.*increase --budget"):
            self.e.team_page(agent="a", view="full", budget=1000)
        self.assertEqual(before, tuple(self.e.db.iterdump()))
        full = self.e.team_page(agent="a", view="full", budget=128000)
        self.assertEqual(full["items"][0]["work"]["offers"], sorted(offers))
        self.assertEqual(full["items"][0]["work"]["summary"], "z" * 1200)
        self.assertIsNone(full["next_cursor"])

    def test_exact_pretty_json_budget_including_envelope_and_final_newline(self):
        self.e.checkpoint("s-a", 1, {"summary": '"\\\n中文' * 180})
        page = self.e.team_page(agent="a", view="full", budget=128000)
        size = len(json.dumps(self.e.envelope(page), ensure_ascii=False, indent=2) + "\n")
        self.assertGreater(size, 1000)
        self.assertEqual(self.e.team_page(agent="a", view="full", budget=size), page)
        with self.assertRaisesRegex(CoworkError, "increase --budget"):
            self.e.team_page(agent="a", view="full", budget=size - 1)

    def test_hot_pages_reuse_focus_admission_and_preserve_protection(self):
        message = self.publish("c", scopes=["experimental"])
        self.e.hot_select("s-d", message["id"], "interesting candidate")
        self.protect(review_seconds=60)
        self.clock.step(61)
        self.assertEqual(self.e.hot_page("s-d")["items"], [])
        unfiltered = self.e.hot_page(view="full")["items"]
        self.assertEqual(unfiltered, [{"type": "hot", **item} for item in self.e.hot_view()])
        self.assertEqual(self.e.db.execute("SELECT mode FROM focus WHERE agent='d'").fetchone()[0], "protected")
        self.release()
        self.assertEqual(self.e.hot_page("s-d")["items"][0]["id"], message["id"])

    def test_hot_provenance_drift_removes_item_and_invalidates_cursor(self):
        (self.root / "proof.md").write_text("version one")
        selected = []
        for i in range(4):
            message = self.publish(title=f"Candidate {i}", summary="s" * 600, evidence=["proof.md"])
            self.e.hot_select("s-d", message["id"], "editor rationale")
            selected.append(message["id"])
        items, pages = self.collect(self.e.hot_page, budget=1700)
        self.assertEqual([row["id"] for row in items], sorted(selected))
        self.assertTrue(pages[0]["next_cursor"])
        (self.root / "proof.md").write_text("version two")
        with self.assertRaisesRegex(CoworkError, "first page"):
            self.e.hot_page(cursor=pages[0]["next_cursor"])
        self.assertEqual(self.e.hot_page()["items"], [])
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM hot").fetchone()[0], 4)

    def test_pages_are_readonly_and_do_not_generate_receipts_or_cursors(self):
        message = self.publish(tags=["needle"])
        self.e.hot_select("s-d", message["id"], "candidate")
        before = tuple(self.e.db.iterdump())
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            self.collect(observer.team_page, budget=1300)
            self.collect(observer.discover_page, session="s-d", tags=["needle"])
            self.collect(observer.hot_page, session="s-d")
            self.assertFalse(observer.db.in_transaction)
            self.assertEqual(observer.db.total_changes, 0)
        self.assertEqual(tuple(self.e.db.iterdump()), before)

    def test_pages_preserve_callers_outer_transaction(self):
        self.e.db.execute("BEGIN")
        try:
            self.e.db.execute("UPDATE work SET rev=99 WHERE agent='a'")
            self.assertEqual(self.e.team_page(agent="a", view="full")["items"][0]["rev"], 99)
            self.assertTrue(self.e.db.in_transaction)
            self.assertEqual(self.e.db.execute("SELECT rev FROM work WHERE agent='a'").fetchone()[0], 99)
        finally:
            self.e.db.rollback()
        self.assertEqual(self.e.db.execute("SELECT rev FROM work WHERE agent='a'").fetchone()[0], 1)

    def test_empty_pages_and_invalid_inputs(self):
        for call in (lambda: self.e.team_page(scope="missing", budget=1000),
                     lambda: self.e.hot_page(budget=1000),
                     lambda: self.e.discover_page("s-d", ["missing"], budget=1000)):
            page = call()
            self.assertEqual(page["items"], [])
            self.assertIsNone(page["next_cursor"])
            self.assertFalse(page["has_more"])
            self.assertLessEqual(response_chars(self.e, page), 1000)
        for budget in (999, 128001, True, 1000.0, "6000"):
            with self.subTest(budget=budget), self.assertRaises(CoworkError):
                self.e.team_page(budget=budget)
        with self.assertRaises(CoworkError):
            self.e.team_page(view="body")
        invalid_json = base64.urlsafe_b64encode(dumps({"v": 1, "o": True}).encode()).decode().rstrip("=")
        for cursor in ("", "broken!", "a" * 2048, invalid_json, 123):
            with self.subTest(cursor=str(cursor)[:30]), self.assertRaisesRegex(CoworkError, "first page"):
                self.e.team_page(cursor=cursor)

    def test_cli_stdout_is_bounded_for_each_list_command(self):
        self.e.checkpoint("s-a", 1, {"summary": '"\\\n中文' * 180})
        for i in range(4):
            message = self.publish(title=f"Result {i}", tags=["needle"], summary='"\\\n中文' * 150)
            self.e.hot_select("s-d", message["id"], "candidate")
        before = tuple(self.e.db.iterdump())
        commands = (("team",), ("discover", "--session", "s-d", "--tag", "needle"), ("hot", "view"))
        for command in commands:
            with self.subTest(command=command), redirect_stdout(io.StringIO()) as output:
                code = main(["--root", str(self.root), *command, "--budget", "2000"])
            self.assertEqual(code, 0, output.getvalue())
            self.assertLessEqual(len(output.getvalue()), 2000)
            result = json.loads(output.getvalue())["result"]
            self.assertEqual(result["view"], "summary")
            self.assertTrue(result["items"])
            self.assertTrue(result["next_cursor"])
        self.assertEqual(before, tuple(self.e.db.iterdump()))
