from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

from helpers import ROOT


class PublicInstallation(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.base = Path(self.t.name).resolve()
        self.path = self.base / "two words 中文"
        self.path.mkdir()
        self.cmd = [sys.executable, "-B", ROOT / "install.py", "--project", self.path,
                    "--config", ROOT / "examples/pair.toml"]

    def invoke(self, *args, rc=0):
        run = subprocess.run([*self.cmd, *args], text=True, capture_output=True, timeout=10, cwd=self.base)
        self.assertEqual(run.returncode, rc, run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        return json.loads(run.stdout if rc == 0 else run.stderr)

    def test_preview_binds_scope_and_preserves_rules(self):
        (self.path / ".gitignore").write_text("build/\n")
        plan = self.invoke()
        self.assertEqual(list(self.path.iterdir()), [self.path / ".gitignore"])
        (self.path / "AGENTS.md").write_text("These directions changed.")
        self.invoke("--apply", plan["plan"], rc=2)
        self.assertFalse((self.path / "cowork").exists())
        applied = self.invoke("--apply", self.invoke()["plan"])
        self.assertFalse(applied["preview"])
        self.assertEqual(self.invoke()["changes"], [])
        self.assertFalse((self.path / "cowork/.state").exists())
        self.assertEqual((self.path / "cowork/project.toml").read_bytes(), (ROOT / "examples/pair.toml").read_bytes())
        self.assertTrue((self.path / "AGENTS.md").read_text().startswith("These directions changed."))
        rules = (self.path / ".gitignore").read_text().splitlines()
        for rule in ("build/", "/cowork/.state/", "/.codex/hooks.json", "/.cowork-next-install-backups/"):
            self.assertIn(rule, rules)
        for name in ("init", "doctor", "overview"):
            run = subprocess.run([sys.executable, "-B", self.path / "cowork/tools/cowork.py", name],
                                 cwd=self.base, capture_output=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue((self.path / "cowork/.state/coordination.sqlite3").is_file())

    def test_parent_pause_checked_before_install(self):
        (self.base / ".codex").mkdir()
        (self.base / ".codex/cowork.paused").touch()
        self.cmd[-1] = self.path / "missing.toml"
        failure = self.invoke(rc=2)
        self.assertIn("paused", failure["error"])
        self.assertEqual(list(self.path.iterdir()), [])

    def test_preview_changes_cannot_be_replayed_in_another_project(self):
        plan = self.invoke()
        self.cmd[4] = self.base / "other"
        self.cmd[4].mkdir()
        self.invoke("--apply", plan["plan"], rc=2)
        self.assertEqual(list(self.cmd[4].iterdir()), [])
