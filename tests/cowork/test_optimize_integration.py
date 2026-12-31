"""Cross-command consistency and portable bootstrap regression checks."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import importlib.util
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from helpers import ProjectCase, ROOT, CONFIG
from cowork_next.common import CoworkError, digest
from cowork_next.engine import Engine
from cowork_next.hooks import handle_hook
from cowork_next import cli


class OptimizeIntegrationTests(ProjectCase):
    def shared(self):
        rid = self.request("b", request_key="cursor-question")["id"]
        self.request("c", request_key="cursor-question")
        return rid

    def test_status_cursor_rejects_waiter_join_without_silent_skip(self):
        rid = self.shared()
        first = self.e.request_status(rid, limit=1)
        self.assertEqual(first["waiters"][0]["agent"], "b")
        self.request("a", request_key="cursor-question")
        with self.assertRaisesRegex(CoworkError, "expired cursor"):
            self.e.request_status(rid, limit=1, cursor=first["next_cursor"])
        seen, cursor = [], None
        while True:
            page = self.e.request_status(rid, limit=1, cursor=cursor)
            seen.extend(w["agent"] for w in page["waiters"])
            cursor = page["next_cursor"]
            if cursor is None:
                break
        self.assertEqual(seen, ["a", "b", "c"])

    def test_status_continuation_requires_matching_cursor(self):
        rid = self.shared()
        first = self.e.request_status(rid, limit=1)
        with self.assertRaisesRegex(CoworkError, "requires --cursor"):
            self.e.request_status(rid, offset=first["next_offset"], limit=1)
        with self.assertRaisesRegex(CoworkError, "does not match cursor"):
            self.e.request_status(rid, offset=2, cursor=first["next_cursor"])
        following = self.e.request_status(rid, offset=1, cursor=first["next_cursor"], limit=20)
        self.assertEqual([w["agent"] for w in following["waiters"]], ["c"])
        self.assertIsNone(following["next_cursor"])

    def test_status_cursor_binds_question_and_answer(self):
        rid = self.shared()
        old = self.e.request_status(rid, limit=1)["next_cursor"]
        other = self.request("b", request_key="other-question")["id"]
        self.request("c", request_key="other-question")
        with self.assertRaisesRegex(CoworkError, "expired cursor"):
            self.e.request_status(other, cursor=old)
        self.e.open_message("s-d", rid)
        self.e.respond("s-d", self.key(), rid, "answer", "Answer with necessary conditions")
        with self.assertRaisesRegex(CoworkError, "expired cursor"):
            self.e.request_status(rid, cursor=old)

    def test_status_cursor_rejects_receipt_or_individual_closure_changes(self):
        rid = self.shared()
        self.e.open_message("s-d", rid)
        answer = self.e.respond("s-d", self.key(), rid, "answer", "Answer with necessary conditions")["reply"]
        old = self.e.request_status(rid, limit=1)["next_cursor"]
        self.e.open_message("s-b", answer)
        with self.assertRaisesRegex(CoworkError, "expired cursor"):
            self.e.request_status(rid, cursor=old)
        old = self.e.request_status(rid, limit=1)["next_cursor"]
        self.e.resolve("s-b", rid, "My own dependency is satisfied")
        with self.assertRaisesRegex(CoworkError, "expired cursor"):
            self.e.request_status(rid, cursor=old)
        self.assertEqual(self.e.request_status(rid)["pending_waiters"], 1)

    def test_status_cursor_is_readonly_and_does_not_consume_a_caller_transaction(self):
        rid = self.shared()
        before = "\n".join(self.e.db.iterdump())
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            page = observer.request_status(rid, limit=1)
            second = observer.request_status(rid, cursor=page["next_cursor"])
            self.assertEqual(second["waiters"][0]["agent"], "c")
        self.assertEqual("\n".join(self.e.db.iterdump()), before)
        with self.e.tx():
            self.e.request_status(rid)
            self.assertTrue(self.e.db.in_transaction)

    def test_status_cli_continuation_is_single_json_and_keeps_state(self):
        rid = self.shared()
        before = "\n".join(self.e.db.iterdump())
        stream = StringIO()
        with redirect_stdout(stream):
            self.assertEqual(cli.main(["--root", str(self.root), "request-status", "--id", rid, "--limit", "1"]), 0)
        first = json.loads(stream.getvalue())["result"]
        stream = StringIO()
        with redirect_stdout(stream):
            self.assertEqual(cli.main(["--root", str(self.root), "request-status", "--id", rid, "--cursor", first["next_cursor"]]), 0)
        self.assertEqual(json.loads(stream.getvalue())["result"]["waiters"][0]["agent"], "c")
        self.assertEqual("\n".join(self.e.db.iterdump()), before)

    def test_list_snapshot_matches_canonical_digest_with_hidden_unicode_metadata(self):
        for items in ([], [{"title": "条件与 \"quotation\"", "nested": [None, True, 1, {"z": "尾部" * 1600}]}]):
            self.assertEqual(self.e._list_snapshot(items),
                             digest({"config_rev": self.e.config_rev, "items": items}))

    def test_list_page_only_projects_the_needed_prefix_or_final_tail(self):
        items = [{"type": "discovery", "id": f"m_preview_{i:06}", "title": "Finding",
                  "summary": "x" * 1600, "scopes": [], "claim": "observed",
                  "interpretation": "candidate only"} for i in range(5000)]
        with patch.object(self.e, "_list_preview", wraps=self.e._list_preview) as project:
            first = self.e._list_page("discover", items, {}, "summary", None, 1600)
            self.assertLess(project.call_count, 10)
        self.assertTrue(first["has_more"])
        self.assertGreater(len(first["items"]), 0)
        with patch.object(self.e, "_list_preview", wraps=self.e._list_preview) as project:
            second = self.e._list_page("discover", items, {}, "summary", first["next_cursor"], 1600)
            self.assertLess(project.call_count, 10)
        self.assertFalse(set(item["id"] for item in first["items"]) &
                         set(item["id"] for item in second["items"]))

    def test_configured_focus_review_interval_is_accepted_by_focus_command(self):
        path = self.root / "cowork/project.toml"
        raw = path.read_text().replace("gate_after_checkpoints = 2", "gate_after_checkpoints = 2\nfocus_review_seconds = 1209600")
        path.write_text(raw)
        self.e.apply_config(raw, self.e.config_rev)
        self.protect("b")
        focus = self.e.db.execute("SELECT * FROM focus WHERE agent='b'").fetchone()
        self.assertEqual(focus["review_at"], self.clock() + 1209600)
        with self.assertRaisesRegex(CoworkError, "review_seconds must be"):
            self.protect("c", review_seconds=2592001)


class PortableJoinHintTests(unittest.TestCase):
    def test_hook_join_hint_works_from_subdirectory_and_quoted_project_path(self):
        spec = importlib.util.spec_from_file_location("optimize_installer", ROOT / "install.py")
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            project = base / "project with 'quotes' and spaces"
            project.mkdir()
            config = base / "project.toml"
            config.write_text(CONFIG)
            installer.install(project, config, apply=True)
            Engine.initialize(project, CONFIG)
            nested = project / "research" / "subfolder"
            nested.mkdir(parents=True)
            out, err = StringIO(), StringIO()
            handle_hook(project, {"hook_event_name": "SessionStart", "session_id": "real-shaped-fixture", "cwd": str(nested), "source": "startup"}, out, err, fixture=True)
            self.assertFalse(err.getvalue())
            context = json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"]
            command = context.split("bind once with ", 1)[1].split(". Installers", 1)[0]
            args = shlex.split(command)
            self.assertEqual(Path(args[1]), project / "cowork/tools/cowork.py")
            args[args.index("--agent") + 1] = "a"
            result = subprocess.run(args, cwd=nested, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(json.loads(result.stdout)["result"]["agent"], "a")
