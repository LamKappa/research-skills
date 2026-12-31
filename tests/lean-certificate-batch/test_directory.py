"""Independent policy stores and frozen replays. All examples are synthetic."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[2] / "skills" / "lean-certificate-batch"
sys.path.insert(0, str(BASE / "scripts"))
import batch


class DirectoryReader(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.rules = self.root / "certificate-rules"
        shutil.copytree(BASE / "examples/rules", self.rules)
        self.index = self.rules / "index.json"
        self.data = json.loads(self.index.read_bytes())
        self.cmd = [sys.executable, "-IB", str(BASE / "scripts/batch.py")]

    def run_cli(self, *args, failure=False):
        process = subprocess.run([*self.cmd, *args], capture_output=True, cwd=self.root, timeout=8)
        if failure:
            self.assertNotEqual(process.returncode, 0)
            self.assertFalse(process.stdout)
            self.assertNotIn(b"Traceback", process.stderr)
            return process.stderr
        self.assertEqual(process.returncode, 0, process.stderr)
        return json.loads(process.stdout)

    def save_index(self):
        self.index.write_text(json.dumps(self.data))

    def test_replay_after_activation_and_rollback(self):
        self.data["active"] = "v1"
        self.save_index()
        original = self.run_cli("start", "--json", "--record", "entry.json")
        self.assertEqual(original["rules"]["version"], "v1")
        self.data["active"] = "v2"
        self.save_index()
        self.assertEqual(self.run_cli("start", "--json")["rules"]["version"], "v2")
        self.assertEqual(self.run_cli("replay", "--record", "entry.json", "--json"), original)
        self.assertEqual(self.run_cli("replay", "--at", "v1", "--expect", original["rules"]["sha256"],
                                      "--json"), original)
        self.data["active"] = "v1"
        self.save_index()
        self.assertEqual(self.run_cli("start", "--json"), original)
        self.assertEqual((self.root / "entry.json").stat().st_mode & 0o777, 0o600)

    def test_describe_is_read_only(self):
        before = self.index.read_bytes()
        entry = self.run_cli("describe", "--version", "v2", "--document", "v2.md", "--audit", "review.txt",
                             "--selector", "teaching-only", "--lean-commit", "no-compiler-in-demo")
        self.assertEqual(entry, self.data["versions"][1])
        self.assertEqual(self.index.read_bytes(), before)

    def test_audit_changed_in_place(self):
        self.run_cli("start", "--record", "p.json", "--json")
        (self.rules / "review.txt").write_text("other checklist")
        self.run_cli("start", "--record", "q.json", failure=True)
        self.run_cli("replay", "--record", "p.json", failure=True)
        self.assertFalse((self.root / "q.json").exists())

    def test_full_replay_catches_changed_toolchain_body_only_does_not(self):
        old = self.run_cli("start", "--record", "p.json", "--json")
        self.data["versions"][1]["lean_commit"] = "other-revision"
        self.save_index()
        self.run_cli("replay", "--record", "p.json", failure=True)
        partial = self.run_cli("replay", "--at", "v2", "--expect", old["rules"]["sha256"], "--json")
        self.assertNotEqual(old["rules"], partial["rules"])
        self.assertEqual(old["body"], partial["body"])

    def test_mixed_index_read_fails(self):
        original = batch.read_file
        def read(root, name, limit):
            data = original(root, name, limit)
            if name == "review.txt":
                self.data["active"] = "v1"
                self.save_index()
            return data
        with patch.object(batch, "read_file", side_effect=read), self.assertRaisesRegex(ValueError, "changed"):
            batch.from_directory(self.rules)

    def test_missing_version_cannot_run_current(self):
        self.run_cli("start", "--record", "entry.json", "--json")
        self.data["active"] = "v1"
        self.data["versions"].pop()
        self.save_index()
        self.run_cli("replay", "--record", "entry.json", failure=True)

    def test_ambiguous_or_unsupported_index(self):
        self.data["versions"].append(self.data["versions"][0])
        self.save_index()
        self.run_cli("start", failure=True)
        self.data["versions"].pop()
        self.data["schema"] = "future"
        self.save_index()
        self.run_cli("start", failure=True)
        self.data["schema"] = "certificate-rules/v1"
        self.save_index()
        self.index.write_text('{"active":"v1",' + self.index.read_text()[1:])
        self.run_cli("start", failure=True)

    def test_rules_cannot_reference_unrelated_locations(self):
        external = self.root / "unrelated"
        external.write_text("unrelated")
        (self.rules / "link.md").symlink_to(external)
        (self.rules / "nested").symlink_to(self.root, target_is_directory=True)
        for name in ("../unrelated", str(external), ".hidden", "nested/unrelated", "link.md", "review.txt"):
            with self.subTest(name=name):
                self.data["versions"][1]["document"] = name
                self.save_index()
                self.run_cli("start", failure=True)

    def test_invalid_body_cannot_leave_receipt(self):
        file = self.rules / "v2.md"
        file.write_bytes(b"\xff" * 8)
        self.data["versions"][1]["sha256"] = batch.sha(file.read_bytes())
        self.save_index()
        self.run_cli("start", "--record", "out.json", failure=True)
        self.assertFalse((self.root / "out.json").exists())

    def test_no_implicit_executable_and_no_sample_fallback(self):
        executable = self.root / "scripts/project"
        executable.parent.mkdir()
        executable.write_text("#!/bin/sh\ntouch ran\n")
        executable.chmod(0o700)
        self.index.unlink()
        self.run_cli("start", failure=True)
        self.assertFalse((self.root / "ran").exists())
        self.run_cli("start", "--reader", "scripts/project", failure=True)
        self.assertFalse((self.root / "ran").exists())

    def test_reader_protocol_is_explicit(self):
        self.run_cli("start", "--rules-dir", "certificate-rules", "--reader", "reader", failure=True)
        self.run_cli("start", "--rules-dir", "", failure=True)

    def test_unicode_and_crlf_bytes_are_not_normalized(self):
        text = "Example δ\r\nα\n"
        file = self.rules / "v2.md"
        file.write_bytes(text.encode("utf-8"))
        self.data["versions"][1]["sha256"] = batch.sha(file.read_bytes())
        self.save_index()
        result = self.run_cli("start", "--json")
        self.assertEqual(result["body"], text)
        self.assertEqual(batch.sha(result["body"].encode()), result["rules"]["sha256"])
