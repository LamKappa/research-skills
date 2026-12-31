"""Exercise isolated release ZIPs with empty user directories and no sibling skills."""
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import skills


class Standalone(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.packages = skills.verify()

    def extract(self, name):
        tmp = tempfile.TemporaryDirectory(prefix="standalone ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve() / "reader workspace"
        self.work.mkdir()
        home, scratch = self.work / "empty home", self.work / "scratch"
        home.mkdir()
        scratch.mkdir()
        self.env = {"LANG": "C", "HOME": str(home), "TMPDIR": str(scratch), "PATH": os.defpath}
        self.pkg = self.work / "skill copies" / name
        files = self.packages[name]
        with zipfile.ZipFile(io.BytesIO(skills.archive(name, files))) as z:
            z.extractall(self.pkg.parent)
        self.assertEqual(list(self.pkg.parent.iterdir()), [self.pkg])

        def intact():
            self.assertEqual({f.relative_to(self.pkg).as_posix(): f.read_bytes()
                              for f in self.pkg.rglob("*") if f.is_file()}, files)
            self.assertEqual(list(home.iterdir()), [])
        self.addCleanup(intact)

    def invoke(self, tool, *args, status=0, json_output=True, package=None):
        path = (package or self.pkg) / tool
        r = subprocess.run([sys.executable, "-IBS", path, *args], env=self.env, cwd=self.work,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=45)
        self.assertEqual(r.returncode, status, (tool, r.stderr[:600], r.stdout[:150]))
        self.assertNotIn(b"Traceback", r.stderr)
        if status == 2:
            return
        return json.loads(r.stdout) if json_output else r.stdout

    def test_search_and_readme_entrypoints(self):
        self.extract("github-search")
        for tool in ("fetch_readmes.py", "search_repositories.py"):
            self.invoke("scripts/" + tool, "--help", json_output=False)
        report = self.invoke("scripts/triage_markdown.py", self.pkg/"examples/catalog.md",
                             "--require", "pairwise intersection", "--prefer", "closed intervals",
                             "--caution", "arbitrary")
        self.assertEqual([s["line_start"] for s in report["snippets"]], [7, 8])

    def test_own_card_without_an_index(self):
        self.extract("method-cards")
        library = self.work / "my library"
        library.mkdir()
        writer = "scripts/write_card.py"
        flags = ["--library", library, "--file", "sample.md", "--draft", self.pkg/"examples/cards/common-time.md"]
        plan = self.invoke(writer, *flags)
        self.assertFalse(plan["saved"])
        self.assertFalse(list(library.iterdir()))
        self.assertTrue(self.invoke(writer, *flags, "--apply", plan["plan"])["saved"])
        for term in ("latest start", "common time"):
            r = self.invoke("scripts/cards.py", "--library", library, "--term", term)
            self.assertEqual(r["hits"][0]["file"], "sample.md")

    def test_checkpoints_and_user_authored_history(self):
        self.extract("research-route-review")
        path = "scripts/check_route.py"
        for anchor, expected in (("sets", "redirect"), ("intervals", "continue")):
            r = self.invoke(path, "--brief", "--project-root", self.pkg/"examples", "handoff.md#" + anchor)
            self.assertEqual(r["action"], expected)
        project = self.work / "proof"
        project.mkdir()
        guide = (self.pkg/"references/checkpoints.md").read_text(encoding="utf-8")
        sample = re.search(r"````md\n(.*?)\n````", guide, re.S)[1]
        (project/"notes.md").write_text(sample+"\n", encoding="utf-8")
        r = self.invoke(path, "--project-root", project, "notes.md#first")
        self.assertEqual(r["action"], "continue")

    def test_archive_revise_recover_and_verify(self):
        self.extract("research-archive")
        db = self.work / "notes.sqlite"
        args = ["scripts/archive.py", "--db", db]
        self.invoke(*args, "init")
        for f in ("sets.json", "sets-correction.json"):
            cmd = [*args, "add", self.pkg / "examples" / f]
            plan = self.invoke(*cmd)
            self.assertFalse(plan["saved"])
            self.assertTrue(self.invoke(*cmd, "--apply", plan["plan"])["saved"])
        current = "meeting-01-revised"
        self.assertEqual(self.invoke(*args, "show", "meeting-01")["record"]["superseded_by"], current)
        self.assertEqual(self.invoke(*args, "resume", "--topic", "meetings")["found"], 1)
        self.assertEqual(self.invoke(*args, "find", "pairwise intersection")["found"], 2)
        self.assertEqual(self.invoke(*args, "verify")["entries"], 2)
        restored = self.work / "restored"
        self.invoke(*args, "restore", current, "--out", restored)
        for name in ("days.txt", "argument.md"):
            self.assertEqual((restored/name).read_bytes(), (self.pkg/"examples"/name).read_bytes())
        self.invoke(*args, "export", "meeting-01", "--out", self.work/"export", status=2)
        self.assertEqual(self.invoke(*args, "export", current, "--out", self.work/"export")["files"], 2)

    def test_stop_and_restart(self):
        self.extract("reproducible-computation")
        script = "scripts/compute.py"
        source = self.pkg / "examples"
        result = self.work / "blocks"
        command = [script, "run", "--program", source/"squares.py", "--checker", source/"check_squares.py",
                   "--input", source/"input.json", "--out", result, "--start", "1", "--stop", "1001",
                   "--size", "300", "--combine", "sum-int"]
        partial = self.invoke(*command, "--limit", "2", status=3)
        self.assertEqual(partial["next_start"], 601)
        check = [script, "verify", "--out", result, "--plan", partial["plan"]]
        self.assertEqual(partial, self.invoke(*check, status=3))
        finished = self.invoke(*command, "--resume")
        self.assertEqual(finished["result"], 333833500)
        self.assertEqual(finished["check"], "passed")
        self.assertEqual(finished, self.invoke(*check))

    def test_paper_and_both_scoring_modes(self):
        self.extract("research-paper-writing")
        root = self.pkg/"examples"
        paper = self.invoke("scripts/papercheck.py", "--root", root, "--tex", "intervals.tex",
                            "--map", "intervals.json", "--brief")
        self.assertEqual(paper["counts"]["claims"], 3)
        score = self.invoke("scripts/panel.py", "--root", root, "--single", "--standard",
                            "--paper", "A=intervals.tex", "--vote", "intervals-review.json")
        self.assertEqual(score["totals"]["score"]["exact"], "835/9")
        pair = self.invoke("scripts/panel.py", "--root", root/"pair", "--rubric", "rubric.json",
                           "--paper", "A=A.md", "--paper", "B=B.md", "--vote", "r1.json", "--vote", "r2.json")
        self.assertEqual(pair["totals"]["means"]["B"]["exact"], "275/3")

    def test_lean_policy_read_does_not_require_a_compiler(self):
        self.extract("lean-certificate-batch")
        actual = self.invoke("scripts/batch.py", "standard", json_output=False)
        self.assertEqual(actual, (self.pkg/"standard/CertificateRules.v1.0.md").read_bytes())

    def test_cowork_disposable_demo_and_new_project(self):
        self.extract("cowork")
        sample = self.invoke("scripts/demo.py")
        self.assertEqual(sample["actual_codex_clients_started"], 0)
        self.assertTrue(all(sample["checks"].values()))
        project = self.work / "empty project"
        project.mkdir()
        (project/"GOAL.md").write_text("Synthetic installation test.\n", encoding="utf-8")
        args = ["install.py", "--project", project, "--config", self.pkg/"examples/pair.toml"]
        plan = self.invoke(*args)
        self.assertFalse((project/"cowork").exists())
        self.assertFalse(self.invoke(*args, "--apply", plan["plan"])["real_codex_verified"])
        tool = "cowork/tools/cowork.py"
        self.assertTrue(self.invoke(tool, "init", package=project)["result"]["initialized"])
        info = self.invoke(tool, "doctor", package=project)["result"]
        self.assertEqual(info["integrity"], "ok")
        self.assertEqual(info["adapter_status"], "unverified_degraded")
