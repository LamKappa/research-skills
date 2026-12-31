"""Public standard, policy adoption and pre-existing project boundaries."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


SKILL = Path(__file__).resolve().parents[2] / "skills" / "lean-certificate-batch"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
import batch


def banner(version="4.35.0", commit="f"*40):
    return f"Lean (version {version}, fixture-platform, commit {commit}, Release)"


class PublicStandard(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "new project"
        self.root.mkdir()
        self.pin = self.root / "lean-toolchain"
        self.pin.write_text("leanprover/lean4:v4.35.0\n")
        self.rules = self.root / "certificate-rules"
        self.receipt = self.root / "rules.json"

    def cli(self, *args, ok=True):
        process = subprocess.run([sys.executable, "-IB", SCRIPTS / "batch.py", *args],
                                 cwd=self.root, capture_output=True, timeout=15)
        if ok:
            self.assertEqual(process.returncode, 0, process.stderr)
        else:
            self.assertNotEqual(process.returncode, 0)
            self.assertFalse(process.stdout)
            self.assertNotIn(b"Traceback", process.stderr)
        return process

    def test_reading_offline_is_exact_and_creates_nothing(self):
        self.pin.unlink()
        doc = self.cli("standard").stdout
        data = json.loads(self.cli("standard", "--json").stdout)
        self.assertEqual(doc, data["body"].encode())
        self.assertEqual(doc, (SKILL / "standard" / data["profile"]["document"]).read_bytes())
        self.assertEqual(batch.sha(doc), data["profile"]["sha256"])
        self.assertEqual(list(self.root.iterdir()), [])
        self.cli("start", ok=False)

    def test_adopt_and_replay_from_another_folder(self):
        reply = json.loads(self.cli("init","--lean-version",banner()).stdout)
        self.assertFalse(reply["batch_started"])
        self.assertFalse(self.receipt.exists())
        self.assertEqual(reply["rules"]["lean_commit"], "f"*40)
        self.assertEqual(reply["rules"]["permitted_axioms"], batch.PERMITTED)
        self.assertEqual((self.rules/"CertificateAudit.lean").read_bytes(),
                         (SKILL/"standard/CertificateAudit.lean").read_bytes())
        self.root = self.root / "work"
        self.root.mkdir()
        options = ("--json", "--record", "receipt.json", "--rules-dir", self.rules, "--lean-version", banner())
        current = json.loads(self.cli("start", *options).stdout)
        frozen = json.loads(self.cli("replay", *options).stdout)
        self.assertEqual(current, frozen)
        self.assertEqual(frozen["rules"], reply["rules"])
        self.assertEqual(frozen["body"].encode(), self.cli("standard").stdout)

    def test_no_implicit_adoption_or_fallback(self):
        self.cli("start", "--record", "rules.json", ok=False)
        self.assertFalse(self.receipt.exists())
        self.rules.mkdir()
        (self.rules/"index.json").write_text("broken")
        self.cli("init", "--lean-version", banner(), ok=False)
        self.cli("start", ok=False)
        self.assertEqual((self.rules/"index.json").read_text(), "broken")

    def test_concurrent_init_does_not_overwrite(self):
        command = [sys.executable,"-IB",SCRIPTS/"batch.py","init","--lean-version",banner()]
        def go(_):
            return subprocess.run(command, cwd=self.root, capture_output=True, timeout=10).returncode
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(go, range(2))), [0,1])
        self.cli("start", "--record", "rules.json")

    def test_custom_policy_survives_updates_to_other_copies(self):
        self.cli("init","--lean-version",banner())
        before = {f.name:f.read_bytes() for f in self.rules.iterdir()}
        self.cli("init","--lean-version",banner(commit="b"*40),ok=False)
        self.assertEqual({f.name:f.read_bytes() for f in self.rules.iterdir()},before)
        (self.rules/"CertificateAudit.lean").write_text("changed")
        self.cli("start", "--record", "rules.json", ok=False)
        self.assertFalse(self.receipt.exists())

    def test_identity_cannot_be_fabricated_from_a_partial_banner(self):
        for value in (banner("4.35.0-rc1"),banner("4.36.0"),banner(commit="abc"),
                      banner()+"\nsecond banner","4.35.0", ""):
            with self.subTest(value=value):
                self.cli("init", "--lean-version",value,ok=False)
                self.assertFalse(self.rules.exists())
        self.cli("init","--lean-version",banner("4.36.0"),"--selector","v4.36.0",ok=False)
        self.assertFalse(self.rules.exists())

    def test_missing_pin_needs_the_real_selector(self):
        self.pin.unlink()
        self.cli("init","--lean-version",banner(),ok=False)
        self.cli("init","--lean-version",banner(),"--selector","leanprover/lean4:v4.35.0")
        self.assertTrue((self.rules/"index.json").is_file())

    def test_same_version_wrong_commit_rejected_before_saving(self):
        self.cli("init", "--lean-version", banner())
        self.cli("start", "--record", "rules.json", "--lean-version", banner(commit="d"*40), ok=False)
        self.assertFalse(self.receipt.exists())
        self.cli("start", "--record", "rules.json", "--lean-version", banner())
        self.cli("replay", "--record", "rules.json", "--lean-version", banner(commit="a"*40), ok=False)

    def test_init_refuses_paths_and_links(self):
        (self.root/"alias").symlink_to(self.root.parent, target_is_directory=True)
        for name in ("", "..", ".", "../rules", "nested/.", "alias/rules", ".policy", str(self.rules)):
            with self.subTest(name=name):
                self.cli("init","--lean-version",banner(),"--rules-dir",name,ok=False)
        self.assertFalse((self.root.parent/"rules").exists())
        self.assertFalse(self.rules.exists())

    def test_invalid_profile_sources_and_allowlist(self):
        for file in [*batch.STANDARD_FILES,"manifest.json"]:
            copy = self.root / file.replace(".", "-")
            shutil.copytree(batch.STANDARD,copy)
            if file == "manifest.json":
                profile=json.loads((copy/file).read_bytes())
                profile["permitted_axioms"].append("unexpected")
                (copy/file).write_text(json.dumps(profile))
            else:
                (copy/file).write_text("changed")
            with self.subTest(file=file), patch.object(batch,"STANDARD",copy), self.assertRaises(ValueError):
                batch.standard_files()

    def test_rulebook_copies_are_not_shared(self):
        self.cli("init","--lean-version",banner())
        doc = self.rules / batch.STANDARD_FILES[0]
        self.assertFalse(os.path.samefile(doc,batch.STANDARD/doc.name))
        doc.write_text("an unpublished change")
        self.cli("start",ok=False)
        self.assertEqual(self.cli("standard").stdout,(batch.STANDARD/doc.name).read_bytes())

    def test_example_runner_rejects_an_untrusted_path_and_existing_directory(self):
        from run_example import run
        with self.assertRaises(ValueError):
            run(Path("lean"), self.root/"out")
        sdk = self.root / "fixture"
        (sdk/"bin").mkdir(parents=True)
        (sdk/"lib/lean").mkdir(parents=True)
        (sdk/"lib/lean/Init.olean").touch()
        fake = sdk/"bin/lean"
        fake.write_text("#!/bin/sh\nexit 1\n")
        fake.chmod(0o700)
        with self.assertRaises(FileExistsError), patch("subprocess.run",side_effect=AssertionError):
            run(fake,self.root)
        with self.assertRaises(ValueError), patch("subprocess.run",side_effect=AssertionError):
            run(fake,self.root/"out",True)
