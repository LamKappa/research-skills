"""The pause must win before probing a migration file or opening a transaction."""
from io import StringIO
from pathlib import Path
from unittest.mock import patch
import os

from helpers import Engine, ProjectCase
from cowork_next.common import CoworkError
from cowork_next.hooks import handle_hook


class PauseOrderTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.marker = self.root / ".codex/cowork.paused"
        self.marker.parent.mkdir()
        self.marker.touch()

    def deny_metadata(self):
        original = os.stat
        def checked(path, *args, **kwargs):
            if not isinstance(path, int) and Path(os.fsdecode(path)).is_relative_to(self.root / "cowork"):
                self.fail("Collaboration path probed before checking pause")
            return original(path, *args, **kwargs)
        return patch.object(os, "stat", checked)

    def test_no_fence_access_during_pause(self):
        with self.deny_metadata(), self.assertRaisesRegex(CoworkError, "paused"):
            Engine(self.root)

    def test_fence_and_pause_together(self):
        (self.root / "cowork/.state/MIGRATION_IN_PROGRESS.json").touch()
        with self.assertRaisesRegex(CoworkError, "paused"):
            Engine(self.root)

    def test_open_writer_observes_new_pause(self):
        before = self.e.db.total_changes
        with self.deny_metadata(), self.assertRaisesRegex(CoworkError, "paused"):
            with self.e.tx():
                self.fail("writer acquired an active transaction")
        self.assertEqual(before, self.e.db.total_changes)
        self.assertFalse(self.e.db.in_transaction)

    def test_hook_ignores_paused_project(self):
        out, err = StringIO(), StringIO()
        data = dict(hook_event_name="SessionStart", session_id="test", cwd=str(self.root))
        with self.deny_metadata():
            self.assertEqual(handle_hook(self.root, data, out, err, fixture=True), 0)
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))

    def test_nested_pause_blocks_hook(self):
        child = self.root / "sub"
        child.mkdir()
        self.marker.rename(child / "marker")
        (child / ".codex").mkdir()
        (child / "marker").rename(child / ".codex/cowork.paused")
        out, err = StringIO(), StringIO()
        data = dict(hook_event_name="SessionStart", session_id="test", cwd=str(child))
        before = self.e.db.total_changes
        self.assertEqual(handle_hook(self.root, data, out, err, fixture=True), 0)
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))
        self.assertEqual(before, self.e.db.total_changes)

    def test_dangling_marker_is_a_pause(self):
        self.marker.unlink()
        self.marker.symlink_to(self.root / "missing")
        with self.deny_metadata(), self.assertRaisesRegex(CoworkError, "paused"):
            Engine(self.root)

    def test_audit_stops_before_configuration(self):
        import importlib.util
        from helpers import ROOT
        spec = importlib.util.spec_from_file_location('audit_order', Path(__file__).resolve().parent / 'session_probe.py')
        audit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(audit)
        with self.assertRaisesRegex(ValueError, "paused"):
            audit.initialize(self.root / 'audit', self.root, 1, 1)
        self.assertFalse((self.root / 'audit').exists())

    def test_audit_plan_observes_later_pause(self):
        import importlib.util
        from helpers import ROOT
        spec = importlib.util.spec_from_file_location('audit_pause', Path(__file__).resolve().parent / 'session_probe.py')
        audit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(audit)
        self.marker.unlink()
        (self.marker.parent / 'hooks.json').write_text('{}')
        plan = self.root / 'audit'
        audit.initialize(plan, self.root, 1, 1)
        self.marker.touch()
        for step in [lambda: audit.checkpoint(plan, 'a', 'phase', [], 'observed'), lambda: audit.report(plan, 'a')]:
            with self.assertRaisesRegex(ValueError, 'paused'):
                step()
        self.assertFalse((plan / 'a-windows.jsonl').exists())

    def test_viewer_declines_snapshot_in_paused_tree(self):
        from test_watch import watch
        folder = self.root / 'subfolder'
        folder.mkdir()
        with self.assertRaises(watch.ViewError):
            watch.Client(self.root.parent, 20, 1, folder / 'unopened.json').fetch()
