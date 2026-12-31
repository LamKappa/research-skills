import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing

SKILL = Path(__file__).resolve().parents[2] / "skills/research-archive"
sys.path.insert(0, str(SKILL / "scripts"))
import archive as arch


class Archive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.docs = self.root / "材料 with spaces"
        shutil.copytree(SKILL / "examples", self.docs)
        self.draft = self.docs / "sets.json"
        self.data = json.loads(self.draft.read_bytes())
        self.db = self.root / "本地记录.sqlite"
        arch.init(self.db)

    def save(self, file=None, incoming=None):
        file = file or self.draft
        preview = arch.add(self.db, file, incoming=incoming)
        self.assertFalse(preview["saved"])
        saved = arch.add(self.db, file, preview["plan"], incoming)
        self.assertEqual(saved["head"], preview["plan"])
        return saved["head"]

    def record(self, key, **info):
        self.draft.write_text(json.dumps(dict(self.data, id=key, **info)))
        return self.save()

    def test_cli_preview_and_no_overwrite(self):
        before = self.db.read_bytes()
        cmd = [sys.executable, "-B", SKILL / "scripts/archive.py", "--db", self.db]
        out = subprocess.run(cmd + ["add", self.draft], check=True, capture_output=True, cwd=self.root)
        self.assertFalse(json.loads(out.stdout)["saved"])
        failed = subprocess.run(cmd + ["init"], capture_output=True)
        self.assertEqual(failed.returncode, 2)
        self.assertEqual(before, self.db.read_bytes())

    def test_original_bytes_recovered_after_source_edit(self):
        old = (self.docs / "days.txt").read_bytes()
        token = self.save()
        (self.docs / "days.txt").write_text("later changes")
        out = self.root / "only one"
        arch.view(self.db, "export", key=self.data["id"], target=out, expected=token)
        self.assertEqual((out / "evidence/01.bin").read_bytes(), old)
        self.assertEqual(arch.view(self.db, "verify")["entries"], 1)
        with self.assertRaises(FileExistsError):
            arch.view(self.db, "export", key=self.data["id"], target=out)

    def test_preview_invalidated_by_evidence_or_competing_entry(self):
        first = arch.add(self.db, self.draft)
        doc = self.docs / "days.txt"
        content = doc.read_bytes()
        doc.write_bytes(content + b"X")
        with self.assertRaises(arch.Invalid):
            arch.add(self.db, self.draft, first["plan"])
        doc.write_bytes(content)
        self.save(self.docs / "intervals.json")
        with self.assertRaises(arch.Invalid):
            arch.add(self.db, self.draft, first["plan"])
        self.assertEqual(arch.view(self.db, "verify")["entries"], 1)

    def test_correction_keeps_history_review_and_deduplicates_bytes(self):
        self.save()
        self.record("rev", kind="review", target="meeting-01", verdict="objects")
        self.record("fix", kind="correction", replaces="meeting-01")
        old = arch.view(self.db, "show", key="meeting-01")["record"]
        self.assertEqual(old["superseded_by"], "fix")
        self.assertEqual(old["review_ids"], ["rev"])
        self.assertEqual(arch.view(self.db, "verify")["objects"], 1)
        current = arch.view(self.db, "resume", topic="meetings")
        self.assertEqual([r["id"] for r in current["records"]], ["fix", "rev"])
        self.assertEqual(arch.view(self.db, "find", query="pairwise intersection")["found"], 3)
        with self.assertRaises(arch.Invalid):
            self.record("another", kind="correction", replaces="meeting-01")
        with self.assertRaises(arch.Invalid):
            self.record("other", kind="review", target="fix", topic="unrelated", verdict="supports")

    def test_search_preserves_counterexample_and_page_revision(self):
        self.save()
        head = self.save(self.docs / "intervals.json")
        page = arch.view(self.db, "resume", topic="meetings", limit=1)
        self.assertEqual(page["next_offset"], 1)
        second = arch.view(self.db, "resume", topic="meetings", limit=1, offset=1, expected=head)
        self.assertEqual(second["records"][0]["kind"], "counterexample")
        with self.assertRaises(arch.Invalid):
            arch.view(self.db, "resume", topic="meetings", offset=1)
        self.record("next")
        with self.assertRaises(arch.Invalid):
            arch.view(self.db, "resume", topic="meetings", offset=1, expected=head)

    def test_received_review_cannot_change_local_state(self):
        self.save()
        self.record("review", kind="review", target="meeting-01", verdict="supports")
        target = self.root / "exchange"
        arch.view(self.db, "export", key="review", target=target)
        self.save(target / "record.json", "foreign")
        entry = arch.view(self.db, "show", key="foreign")["record"]
        self.assertEqual(entry["source_status"], "received-unreviewed")
        self.assertNotIn("verdict", entry)
        self.assertEqual(arch.view(self.db, "show", key="meeting-01")["record"]["review_ids"], ["review"])
        (target / "evidence/01.bin").write_bytes(b"bad")
        with self.assertRaises(arch.Invalid):
            arch.add(self.db, target / "record.json", incoming="replay")

    def test_path_escape_duplicate_key_and_invalid_link(self):
        (self.docs / "alias.txt").symlink_to(self.root / "本地记录.sqlite")
        for path in ("alias.txt", "../other", "/absolute", ".hidden"):
            with self.subTest(path=path), self.assertRaises(arch.Invalid):
                self.record("bad", evidence=[path])
        self.draft.write_text('{"topic":"a","topic":"b"}')
        with self.assertRaisesRegex(arch.Invalid, "duplicate"):
            arch.add(self.db, self.draft)

    def test_evidence_damage_detected(self):
        self.save()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE blobs SET content=?", (b"changed",))
        for action in ("verify", "show"):
            with self.assertRaisesRegex(arch.Invalid, "evidence"):
                arch.view(self.db, action, key="meeting-01")

    def test_history_damage_detected(self):
        self.save()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE entries SET previous='bad'")
        with self.assertRaisesRegex(arch.Invalid, "history"):
            arch.view(self.db, "verify")

    def test_read_queries_leave_no_files_or_changes(self):
        self.save()
        before = self.db.read_bytes()
        files = set(self.root.iterdir())
        for action in ("verify", "show", "find", "resume"):
            arch.view(self.db, action, key="meeting-01", query="交", topic="meetings")
        self.assertEqual(set(self.root.iterdir()), files)
        self.assertEqual(before, self.db.read_bytes())

    def test_restore_preserves_relative_links_and_refuses_to_overwrite(self):
        notes = self.docs / "proof"
        notes.mkdir()
        (notes / "handoff.md").write_text("[proof](argument.md)")
        (notes / "argument.md").write_text("The common point is the latest start.")
        self.record("paths", evidence=["proof/handoff.md", "proof/argument.md"])
        folder = self.root / "replay"
        report = arch.view(self.db, "restore", key="paths", target=folder)
        self.assertEqual(report["files"], 2)
        for name in ("handoff.md", "argument.md"):
            self.assertEqual((folder / "proof" / name).read_bytes(), (notes / name).read_bytes())
        with self.assertRaises(FileExistsError):
            arch.view(self.db, "restore", key="paths", target=folder)
