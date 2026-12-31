import json
import io
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import skills


class Packaging(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog, cls.data = skills.verify()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()

    def test_each_archive_has_one_root_and_its_license(self):
        for name, files in self.data.items():
            with self.subTest(skill=name):
                blob = skills.archive(name, files)
                self.assertEqual(blob, skills.archive(name, dict(reversed(list(files.items())))))
                with zipfile.ZipFile(io.BytesIO(blob)) as z:
                    self.assertTrue(all(p.startswith(name + "/") for p in z.namelist()))
                    for path in ["SKILL.md", "LICENSE", "agents/openai.yaml"]:
                        self.assertEqual(z.read(name + "/" + path), files[path])
                    self.assertIsNone(z.testzip())
                    for item in z.infolist():
                        self.assertEqual(item.extra, b"")
                        self.assertEqual(item.date_time, (1980, 1, 1, 0, 0, 0))

    def test_subset_and_new_output_only(self):
        name = next(iter(self.data))
        sha = skills.build(self.catalog["version"], [name], self.data, self.work / "out")
        self.assertEqual(len(sha), 1)
        self.assertEqual(len(list((self.work / "out").iterdir())), 2)
        with self.assertRaises(FileExistsError):
            skills.build(self.catalog["version"], [name], self.data, self.work / "out")

    def test_preview_install_and_refuse_existing(self):
        for name, files in self.data.items():
            root = self.work / (name + " 示例")
            root.mkdir()
            plan = skills.install(root, name, files)
            self.assertFalse(plan["installed"])
            self.assertEqual(list(root.iterdir()), [])
            with self.assertRaises(skills.Invalid):
                skills.install(root, name, files, "invalid")
            dest = Path(skills.install(root, name, files, plan["plan"])["destination"])
            self.assertEqual({f.relative_to(dest).as_posix(): f.read_bytes() for f in dest.rglob("*")
                              if f.is_file()}, files)
            with self.assertRaisesRegex(skills.Invalid, "already exists"):
                skills.install(root, name, files)

    def test_parent_pause_and_links(self):
        root = self.work / "project"
        root.mkdir()
        (self.work / ".codex").mkdir()
        (self.work / ".codex/cowork.paused").touch()
        with self.assertRaisesRegex(skills.Invalid, "paused"):
            skills.install(root, "cowork", self.data["cowork"])
        (root / ".agents").symlink_to(self.work, target_is_directory=True)
        with self.assertRaises(skills.Invalid):
            skills.install(root, "method-cards", self.data["method-cards"])

    def test_changed_bytes_or_unlisted_files(self):
        tree = self.work / "copy"
        shutil.copytree(ROOT / "skills", tree / "skills")
        shutil.copyfile(ROOT / "catalog.json", tree / "catalog.json")
        new = tree / "skills/github-search/unreviewed.md"
        new.write_text("private draft")
        with self.assertRaisesRegex(skills.Invalid, "unexpected"):
            skills.verify(tree)
        new.unlink()
        file = tree / "skills/lean-certificate-batch/LICENSES/MIT.txt"
        file.write_text("altered")
        with self.assertRaisesRegex(skills.Invalid, "digest mismatch"):
            skills.verify(tree)
        file.unlink()
        file.symlink_to(ROOT / "skills/lean-certificate-batch/LICENSES/MIT.txt")
        with self.assertRaisesRegex(skills.Invalid, "invalid file"):
            skills.verify(tree)

    def test_reject_duplicate_keys_or_path_traversal(self):
        with self.assertRaises(skills.Invalid):
            skills.unique([("x", 1), ("x", 2)])
        for p in ("../draft", "a/../b", "a/.settings", "C:/file", "/file", "x\\y"):
            with self.assertRaises(skills.Invalid):
                skills.safe_file(ROOT, p)

    def test_root_links(self):
        for file in ("README.md", "README.en.md", "README.zh-CN.md", "THIRD_PARTY.md"):
            for link in skills.markdown_links((ROOT / file).read_text(encoding="utf-8")):
                if not link.startswith(("https://", "#")):
                    self.assertTrue((ROOT / link.split("#")[0]).exists(), (file, link))
