"""Behavioral checks spanning CLI serialization, receipt semantics and work revisions."""
import json
import subprocess
import sys
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock

from helpers import ProjectCase, ROOT
from cowork_next.common import CoworkError
from cowork_next import cli
from cowork_next.engine import Engine


class RepairIntegrationTests(ProjectCase):
    def cli(self, *args, ok=True):
        process = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/cowork.py"), "--root", str(self.root), *args],
            capture_output=True, text=True, timeout=10,
        )
        if ok:
            self.assertEqual(process.returncode, 0, process.stderr)
            return json.loads(process.stdout)["result"], process.stdout
        self.assertEqual(process.returncode, 2, process.stderr)
        self.assertNotIn("Traceback", process.stderr)
        return process

    def database_state(self):
        return "\n".join(self.e.db.iterdump())

    def test_identical_checkpoint_preserves_revision_events_and_freshness(self):
        before = self.database_state()
        self.clock.step(self.e.policy["work_stale_seconds"] + 1)
        result = self.e.checkpoint("s-a", 1, {"summary": "Initial work"})
        self.assertFalse(result["changed"])
        self.assertEqual(result["rev"], 1)
        self.assertEqual(self.database_state(), before)
        self.assertTrue(next(a for a in self.e.team() if a["id"] == "a")["possibly_stale"])

    def test_normalized_and_empty_checkpoints_are_noops(self):
        before = self.database_state()
        for patch in ({"scopes": ["stable", "stable"]}, {}, {"summary": "Initial work", "needs": []}):
            result = self.e.checkpoint("s-a", 1, patch)
            self.assertFalse(result["changed"])
            self.assertEqual(result["rev"], 1)
        self.assertEqual(self.database_state(), before)

    def test_noop_still_requires_current_revision(self):
        before = self.database_state()
        with self.assertRaisesRegex(CoworkError, "stale checkpoint"):
            self.e.checkpoint("s-a", 0, {"summary": "Initial work"})
        self.assertEqual(self.database_state(), before)

    def test_substantive_checkpoint_advances_once_and_updates_peers(self):
        old_events = self.e.db.execute("SELECT count(*) FROM events WHERE kind='work.updated'").fetchone()[0]
        self.clock.step()
        result = self.e.checkpoint("s-a", 1, {"summary": "A newly verified result"})
        self.assertTrue(result["changed"])
        self.assertEqual(result["rev"], 2)
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM events WHERE kind='work.updated'").fetchone()[0], old_events + 1)
        current = next(a for a in self.e.team() if a["id"] == "a")
        self.assertEqual(current["work"]["summary"], "A newly verified result")
        self.assertEqual(current["updated"], self.clock())

    def test_cli_noop_result_matches_persistent_revision(self):
        before = self.database_state()
        result, _ = self.cli("checkpoint", "--session", "s-a", "--expect-rev", "1", "--data", '{"summary":"Initial work"}')
        self.assertEqual((result["changed"], result["rev"]), (False, 1))
        self.assertEqual(self.database_state(), before)

    def test_cli_summary_pages_are_bounded_and_readonly(self):
        mid = self.publish(tags=["shared-technique"])["id"]
        self.e.hot_select("s-d", mid, "Relevant shared result")
        before = self.database_state()
        commands = [
            ("team", "--agent", "a"),
            ("team", "--scope", "stable"),
            ("discover", "--session", "s-b", "--tag", "shared-technique"),
            ("hot", "view", "--session", "s-b"),
            ("peek", "--session", "s-b", "--ids", mid),
        ]
        for command in commands:
            with self.subTest(command=command):
                result, output = self.cli(*command, "--budget", "2000")
                self.assertLessEqual(len(output), 2000)
                self.assertIsInstance(result["items"], list)
                self.assertEqual(self.database_state(), before)
        result, _ = self.cli("team", "--agent", "a", "--view", "full")
        self.assertEqual(len(result["items"]), 1)

    def test_cli_only_body_and_full_create_read_receipts(self):
        mid = self.publish(metadata={"assumptions": "Triangle inequality"})["id"]
        before = self.database_state()
        for view in ("summary", "metadata", "evidence"):
            with self.subTest(view=view):
                _, output = self.cli("open", "--session", "s-b", "--id", mid, "--view", view, "--budget", "2000")
                self.assertLessEqual(len(output), 2000)
                self.assertEqual(self.database_state(), before)
                self.assertIsNone(self.row(mid, "b")["read_at"])
        result, output = self.cli("open", "--session", "s-b", "--id", mid, "--budget", "2000")
        self.assertEqual(result["body"], "Details and conditions")
        self.assertNotIn("metadata", result)
        self.assertLessEqual(len(output), 2000)
        self.assertIsNotNone(self.row(mid, "b")["read_at"])

    def test_cli_oversize_explicit_view_is_actionable_and_atomic(self):
        mid = self.publish(body="X" * 10000, metadata={"assumptions": "Y" * 3000})["id"]
        before = self.database_state()
        error = self.cli("open", "--session", "s-b", "--id", mid, "--view", "full", "--budget", "1000", ok=False)
        self.assertIn("budget", error.stdout + error.stderr)
        self.assertEqual(self.database_state(), before)
        result, output = self.cli("open", "--session", "s-b", "--id", mid, "--limit", "8000", "--budget", "2000")
        self.assertLessEqual(len(output), 2000)
        self.assertEqual(result["next_offset"], len(result["body"]))
        self.assertGreater(result["next_offset"], 0)

    def test_checkpoint_sync_returns_one_json_with_or_without_batch(self):
        args = ("checkpoint", "--session", "s-a", "--expect-rev", "1", "--data", '{"summary":"Initial work"}', "--sync")
        initial, _ = self.cli(*args)
        self.assertFalse(initial["changed"])
        self.assertTrue(initial["sync"]["text"])
        self.assertIsNotNone(initial["sync"]["batch"])
        quiet, _ = self.cli(*args)
        self.assertEqual(quiet["sync"], {"text": "", "batch": None})
        self.assertEqual(quiet["rev"], 1)

    def test_cancelled_sync_still_returns_one_empty_json(self):
        for command in (("sync", "--session", "s-b"),
                        ("checkpoint", "--session", "s-a", "--expect-rev", "1", "--data", "{}", "--sync")):
            stream = StringIO()
            with mock.patch.object(Engine, "emit", return_value=False), redirect_stdout(stream):
                code = cli.main(["--root", str(self.root), *command])
            self.assertEqual(code, 0)
            result = json.loads(stream.getvalue())["result"]
            sync = result["sync"] if command[0] == "checkpoint" else result
            self.assertEqual(sync, {"text": "", "batch": None})

    def test_checkpoint_sync_writer_failure_does_not_commit_emission(self):
        before = self.e.db.execute("SELECT used_chars,critical_chars FROM sessions WHERE id='s-a'").fetchone()
        # First actual output fails; the second call records the CLI error in memory.
        with mock.patch.object(cli, "write_json", side_effect=[OSError("closed output"), None]):
            code = cli.main(["--root", str(self.root), "checkpoint", "--session", "s-a", "--expect-rev", "1", "--data", "{}", "--sync"])
        self.assertEqual(code, 2)
        after = self.e.db.execute("SELECT used_chars,critical_chars FROM sessions WHERE id='s-a'").fetchone()
        self.assertEqual(tuple(after), tuple(before))
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM batches WHERE status='emitted'").fetchone()[0], 0)
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM batches WHERE status='prepared'").fetchone()[0], 1)
