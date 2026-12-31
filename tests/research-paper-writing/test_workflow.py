"""Check the packaged manuscript and the 27-item example in a new reader's workspace."""
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[2] / "skills" / "research-paper-writing"


class PublicWriting(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "review copies"
        self.root.mkdir()
        self.tex = (SKILL / "examples/intervals.tex").read_text(encoding="utf-8")
        self.path = self.root / "article.tex"
        self.path.write_text(self.tex, encoding="utf-8")
        (self.root / "map.json").write_bytes((SKILL / "examples/intervals.json").read_bytes())
        (self.root / "rubric.json").write_bytes((SKILL / "assets/panel.json").read_bytes())

    def tool(self, command, *args, status=0):
        run = subprocess.run([sys.executable, "-IB", SKILL / "scripts" / command,
                              "--root", self.root, *args], capture_output=True, cwd=self.root.parent, timeout=12)
        self.assertEqual(run.returncode, status, run.stderr)
        if status == 2:
            self.assertFalse(run.stdout)
            return
        return json.loads(run.stdout)

    def test_edit_in_proof_needs_a_reader_even_when_statement_is_unchanged(self):
        args = ["--tex", "article.tex", "--map", "map.json"]
        before = self.tool("papercheck.py", *args)
        self.assertEqual(before["verdict"], "no_findings")
        (self.root / "first.json").write_text(json.dumps(before))
        original = "Disjointness is equivalent"
        self.assertIn(original, self.tex)
        self.path.write_text(self.tex.replace(original, "For these half-open intervals, disjointness is equivalent"))
        after = self.tool("papercheck.py", *args, "--baseline", "first.json")
        self.assertEqual(after["verdict"], "review")
        self.assertEqual(after["changes"]["review_claims"], [])
        self.assertEqual(after["changes"]["outside_blocks"], ["article.tex"])
        self.assertIn("outside_blocks", (SKILL / "references/checks.md").read_text())

    def test_normalized_paths_and_read_only_access(self):
        self.tool("papercheck.py", "--tex", "./article.tex", status=2)
        before = sorted(p.name for p in self.root.iterdir())
        out = self.tool("papercheck.py", "--tex", "article.tex", "--map", "map.json", "--brief")
        self.assertEqual([out["counts"][k] for k in ("labels", "claims", "statements")], [6, 3, 2])
        self.assertEqual(before, sorted(p.name for p in self.root.iterdir()))

    def test_six_orders_and_full_rubric(self):
        args = ["--rubric", "rubric.json"]
        for draft in "ABC":
            filename = draft + ".tex"
            (self.root / filename).write_text(self.tex + "\n% test copy " + draft + "\n")
            args.extend(["--paper", draft + "=" + filename])
        ballots = []
        for i, order in enumerate(itertools.permutations("ABC"), 1):
            vote = self.tool("panel.py", *args, "--template", f"r{i}", "--order", *order)
            for paper in vote["papers"]:
                self.assertEqual(len(paper["items"]), 27)
                paper.update(coverage="Fixture only", claim="Synthetic arithmetic check", status="complete")
                for entry in paper["items"].values():
                    self.assertIsNone(entry["score"])
                    entry.update(score={"A":4,"B":3,"C":2}[paper["id"]], loc="Example",
                                 why="Deterministic test value", edit="No editorial decision")
            filename = f"r{i}.json"
            (self.root / filename).write_text(json.dumps(vote))
            ballots += ["--vote", filename]
        result = self.tool("panel.py", *args, *ballots)
        self.assertEqual(result["common_weight"], 100)
        self.assertEqual(result["distinct_orders"], 6)
        self.assertEqual(result["raw_count"], 486)
        self.assertEqual(result["positions"]["C"], [2, 2, 2])
        self.assertEqual(result["totals"]["means"]["B"]["exact"], "75")
        self.assertEqual(result["totals"]["meets_margin_and_votes"], ["A"])
        self.assertTrue(result["checked_ballot_bindings"])
        (self.root / "B.tex").write_text(self.tex)
        self.tool("panel.py", *args, *ballots, status=2)
