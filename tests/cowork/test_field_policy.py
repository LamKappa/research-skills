"""Configuration boundaries, continued obligations and honest queue summaries."""
import json
import subprocess
import sys

from helpers import ProjectCase, ROOT, CONFIG
from cowork_next.common import CoworkError, dumps, loads
from cowork_next.config import parse_config
from cowork_next.engine import Engine


class FieldPolicyTests(ProjectCase):
    def restrict(self, aid, peers):
        raw = (self.root / "cowork/project.toml").read_text()
        raw = raw.replace('id = "' + aid + '"', 'id = "' + aid + '"\ncollaborators = ' + json.dumps(peers))
        (self.root / "cowork/project.toml").write_text(raw)
        self.e.apply_config(raw, self.e.config_rev)

    def test_optional_bounds_are_symmetric_and_roles_do_not_create_policy(self):
        self.assertTrue(self.e._peer_allowed("a", "b"))
        self.restrict("b", ["d"])
        self.assertFalse(self.e._peer_allowed("a", "b"))
        self.assertFalse(self.e._peer_allowed("b", "a"))
        self.assertTrue(self.e._peer_allowed("b", "d"))
        self.assertTrue(self.e._peer_allowed("user", "b"))

    def test_invalid_collaborators_fail_before_configuration_is_stored(self):
        for peers in ('["unknown"]', '["a"]', '["b", "b"]', '"b"'):
            with self.subTest(peers=peers), self.assertRaises(CoworkError):
                parse_config(CONFIG.replace('id = "a"', 'id = "a"\ncollaborators = ' + peers))
        parsed = parse_config(CONFIG.replace('id = "a"', 'id = "a"\ncollaborators = []'))
        self.assertEqual(parsed["agents"][0]["collaborators"], [])

    def test_older_normalized_configuration_gains_defaults_without_writes(self):
        row = self.e.db.execute("SELECT normalized FROM configs WHERE rev=1").fetchone()
        cfg = loads(row[0])
        cfg["policy"].pop("ordinary_unread_reminder_seconds")
        cfg["policy"].pop("ordinary_read_reminder_seconds")
        self.e.db.execute("UPDATE configs SET normalized=? WHERE rev=1", (dumps(cfg),))
        before = list(self.e.db.iterdump())
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            self.assertEqual(reader.policy["ordinary_unread_reminder_seconds"], 120)
            self.assertEqual(reader.policy["ordinary_read_reminder_seconds"], 600)
        self.assertEqual(before, list(self.e.db.iterdump()))

    def test_new_requests_and_new_waiters_obey_bounds_existing_request_can_close(self):
        req = self.request(author="a", target="b", request_key="shared", scopes=["stable"])["id"]
        self.e.open_message("s-b", req)
        self.e.respond("s-b", self.key(), req, "accept", "I will examine this")
        self.restrict("b", ["d"])
        with self.assertRaisesRegex(CoworkError, "collaboration boundary"):
            self.request(author="a", target="b")
        with self.assertRaisesRegex(CoworkError, "collaboration boundary"):
            self.request(author="c", target="b", request_key="shared", scopes=["stable"])
        self.e.followup("s-a", self.key(), req, "Here is the requested extra detail")
        answer = self.e.respond("s-b", self.key(), req, "answer", "The existing question is answered.")["reply"]
        self.assertEqual(self.e.admission("a", self.e._msg(answer), self.row(answer, "a"))["state"], "eligible")
        self.e.open_message("s-a", answer)
        self.assertEqual(self.e.resolve("s-a", req, "Answer verified")["state"], "resolved")

    def test_old_ordinary_messages_pause_but_revisions_and_corrections_reach_readers(self):
        old = self.publish(to={"b": "shared result"})["id"]
        self.restrict("b", ["d"])
        self.assertEqual(self.e.admission("b", self.e._msg(old), self.row(old, "b"))["reason"], "COLLABORATION_BOUNDARY")
        with self.assertRaisesRegex(CoworkError, "use revise"):
            self.publish(replaces=old, to={"b": "attempted ordinary override"})
        revised = self.e.revise("s-a", self.key(), old, {"title": "Corrected result", "body": "The corrected conditions.", "scopes": ["stable"]})["id"]
        self.assertIsNotNone(self.row(revised, "b"))
        self.assertEqual(self.e.admission("b", self.e._msg(revised), self.row(revised, "b"))["state"], "eligible")
        notice = self.e.correct("s-a", self.key(), revised, "withdraw", "A counterexample invalidates the claim")["id"]
        self.assertIsNotNone(self.row(notice, "b"))

    def test_object_label_notification_does_not_block_maintainer_after_bound_change(self):
        self.object("stable", "a")
        self.restrict("b", ["d"])
        result = self.e.set_label("s-a", "Stable", "stable", 0)
        self.assertIsNotNone(self.row(result["notice"], "b"))
        self.assertEqual(self.e.db.execute("SELECT object_id FROM labels WHERE name='Stable'").fetchone()[0], "stable")

    def test_discovery_peer_candidates_obey_bounds_without_hiding_readable_history(self):
        self.e.checkpoint("s-b", 1, {"offers": ["technique"]})
        self.restrict("b", ["d"])
        self.assertFalse(self.e.discover("s-a", ["technique"])["peers"])
        self.assertFalse(self.e.discover_page("s-a", ["technique"])["items"])

    def test_unread_label_notice_survives_a_later_pointer_move_across_boundary(self):
        for obj in ("stable", "v2", "v3"):
            self.object(obj, "a")
        first = self.e.set_label("s-a", "Stable", "stable", 0)["notice"]
        self.e.open_message("s-b", first)
        self.e.handle("s-b", first, "considered", "Original definition recorded")
        self.restrict("b", ["d"])
        second = self.e.set_label("s-a", "Stable", "v2", 1)["notice"]
        third = self.e.set_label("s-a", "Stable", "v3", 2)["notice"]
        self.assertIsNotNone(self.row(second, "b"))
        self.assertIsNone(self.row(third, "b"))
        self.assertEqual(self.e.admission("b", self.e._msg(second), self.row(second, "b"))["state"], "eligible")
        self.assertIn(second, self.e.sync("s-b")["text"])

    def test_queue_status_separates_answer_confirmation_from_unhandled_indices(self):
        req = self.request(author="a", target="b")["id"]
        self.e.open_message("s-b", req)
        answer = self.e.respond("s-b", self.key(), req, "answer", "A complete answer")["reply"]
        before = list(self.e.db.iterdump())
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            b = reader.queue_page("b")["items"][0]
            a = reader.queue_page("a")["items"][0]
        self.assertEqual(before, list(self.e.db.iterdump()))
        self.assertEqual(b["answered_waiting_peer"], 1)
        self.assertEqual(b["accepted_requests"], 0)
        self.assertEqual(b["closed_request_unhandled_indices"], 0)
        self.assertEqual(a["awaiting_your_confirmation"], 1)
        self.e.open_message("s-a", answer)
        self.e.resolve("s-a", req, "Confirmed")
        closed = self.e.queue_page("b")["items"][0]
        self.assertEqual(closed["closed_request_unhandled_indices"], 1)
        self.assertEqual(closed["capacity_count"], 0)
        self.assertEqual(closed["native_unhandled"], 1)

    def test_queue_pagination_is_bounded_and_does_not_hydrate_bodies(self):
        self.publish(body="x" * 60000)
        before = list(self.e.db.iterdump())
        sql = []
        self.e.db.set_trace_callback(sql.append)
        page = self.e.queue_page(budget=1900)
        self.e.db.set_trace_callback(None)
        self.assertLessEqual(len(json.dumps(self.e.envelope(page), ensure_ascii=False, indent=2)), 1900)
        self.assertTrue(page["has_more"])
        items = list(page["items"])
        while page["has_more"]:
            page = self.e.queue_page(cursor=page["next_cursor"], budget=1900)
            items.extend(page["items"])
        self.assertEqual(sorted(x["agent"] for x in items), list("abcd"))
        self.assertFalse(any("body" in query.lower() for query in sql))
        self.assertEqual(before, list(self.e.db.iterdump()))

    def test_cli_readonly_queue_and_preview_do_not_write(self):
        before = list(self.e.db.iterdump())
        base = [sys.executable, "-B", str(ROOT / "scripts/cowork.py"), "--root", str(self.root)]
        for argv in (["queue-status", "--agent", "b"],
                     ["preview-publish", "--session", "s-a", "--data", json.dumps({"title": "Preview", "body": "Text", "to": {"b": "relevance"}})]):
            p = subprocess.run(base + argv, capture_output=True, text=True, timeout=15)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("result", json.loads(p.stdout))
        self.assertEqual(before, list(self.e.db.iterdump()))
