"""Reproduce the public scores, including missing items, stale copies and mode changes."""
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[2] / "skills/research-paper-writing"


class OneReading(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "reading copies"
        shutil.copytree(SKILL / "examples", self.root)
        self.work = self.root / "intervals-review.json"
        self.ballot = json.loads(self.work.read_bytes())
        self.rubric = json.loads((SKILL / "assets/panel.json").read_bytes())
        self.entries = self.ballot["papers"][0]["items"]
        self.mode = ["--single", "--standard", "--paper", "A=intervals.tex"]

    def tool(self, *args, code=0):
        r = subprocess.run([sys.executable, "-IBS", SKILL / "scripts/panel.py",
                            "--root", self.root, *args], cwd=self.root.parent,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
        self.assertEqual(r.returncode, code, (r.stderr, r.stdout[:160]))
        if code == 2:
            self.assertNotIn(b"Traceback", r.stderr)
            self.assertEqual(r.stdout, b"")
            return
        return json.loads(r.stdout)

    def read(self, code=0, extra=()):
        self.work.write_text(json.dumps(self.ballot), encoding="utf-8")
        return self.tool(*self.mode, "--vote", self.work.name, *extra, code=code)

    def test_single_supplied_form_exact_arithmetic(self):
        scores = [r for r in self.rubric["items"] if self.entries[r["id"]]["score"] is not None]
        total = sum(self.entries[r["id"]]["score"] * r["weight"] for r in scores)
        weight = sum(r["weight"] for r in scores)
        report = self.tool(*self.mode, "--vote", self.work.name)
        self.assertEqual((total, weight), (334, 90))
        self.assertEqual(report["totals"], {"score": {"display": "92.78", "exact": str(Fraction(25 * total, weight))}})
        self.assertEqual(report["omitted"], ["A04", "B03", "F03"])
        self.assertEqual(report["missing_required"], [])
        self.assertTrue(report["adjudication_required"])
        self.assertEqual(report["issues"][0]["item"], "B04")
        self.assertNotIn("highest", report)
        self.assertNotIn("pairs", report)
        self.assertNotIn("meets_margin_and_votes", report["totals"])

    def test_template_keeps_every_criterion_and_the_reading_copy(self):
        new = self.tool(*self.mode, "--template", "fresh")
        self.assertEqual(new["order"], ["A"])
        self.assertEqual(new["mode"], "single")
        self.assertEqual(new["papers_sha256"], self.ballot["papers_sha256"])
        self.assertEqual(new["rubric_sha256"], self.ballot["rubric_sha256"])
        self.assertEqual(new["papers"][0]["items"].keys(), self.entries.keys())
        self.assertTrue(all(v["score"] is None for v in new["papers"][0]["items"].values()))
        self.ballot = new
        self.read(code=2)

    def test_one_missing_optional_item_below_coverage(self):
        self.entries["A01"]["score"] = None
        report = self.read(code=1)
        self.assertEqual(report["common_weight"], 87)
        self.assertIsNone(report["totals"])
        self.assertEqual(report["missing_required"], [])

    def test_missing_required_with_high_coverage(self):
        for value in self.entries.values():
            value["score"] = 4
        self.entries["D03"]["score"] = None
        r = self.read(code=1)
        self.assertEqual(r["common_weight"], 94)
        self.assertEqual(r["missing_required"], ["D03"])
        self.assertIsNone(r["totals"])
        self.entries["D03"]["score"] = 0
        r = self.read()
        self.assertEqual(r["common_weight"], 100)
        self.assertEqual(r["totals"]["score"]["display"], "94.00")

    def test_mode_cannot_replace_a_panel_or_reuse_legacy_ballots(self):
        self.tool("--standard", "--paper", "A=intervals.tex", "--vote", self.work.name, code=2)
        self.read(code=2, extra=["--vote", "pair/r1.json"])
        self.read(code=2, extra=["--paper", "B=pair/B.md"])
        self.read(code=2, extra=["--legacy-unbound"])
        self.read(code=2, extra=["--pin", "pins.json"])
        self.read(code=2, extra=["--rubric", "pair/rubric.json"])
        self.ballot.pop("mode")
        self.read(code=2)

    def test_local_rubric_and_fixed_inputs(self):
        shutil.copyfile(SKILL / "assets/panel.json", self.root / "rubric.json")
        self.mode[1:2] = ["--rubric", "rubric.json"]
        shapes = self.read()
        self.assertEqual(shapes["common_weight"], 90)
        pin = {"files":{key: hashlib.sha256((self.root / key).read_bytes()).hexdigest()
                        for key in ("rubric.json", self.work.name)}, "papers":self.ballot["papers_sha256"]}
        (self.root / "pins.json").write_text(json.dumps(pin))
        self.assertTrue(self.read(extra=["--pin", "pins.json"])["checked_input_pin"])
        self.entries["A01"]["score"] = 3
        self.read(code=2, extra=["--pin", "pins.json"])
        (self.root / "rubric.json").write_text(json.dumps(self.rubric))
        self.read(code=2)

    def test_revision_needs_a_new_ballot(self):
        p = self.root / "intervals.tex"
        p.write_bytes(p.read_bytes() + b"\n% A later version\n")
        self.read(code=2)
        self.assertNotEqual(self.tool(*self.mode, "--template", "fresh")["papers_sha256"],
                            self.ballot["papers_sha256"])

    def test_comparison_example_exposes_objection(self):
        r = self.tool("--rubric","pair/rubric.json","--paper","A=pair/A.md","--paper","B=pair/B.md",
                      "--vote","pair/r1.json","--vote","pair/r2.json")
        self.assertTrue(r["checked_ballot_bindings"])
        self.assertEqual(r["raw_count"], 12)
        self.assertEqual(r["issue_levels"], {"X": 2})
        self.assertEqual(r["distinct_orders"], 2)
        self.assertEqual(r["totals"]["means"]["A"]["exact"], "275/12")
        self.assertEqual(r["totals"]["means"]["B"]["exact"], "275/3")
        self.assertEqual(r["totals"]["pairs"][0]["gap"]["display"], "-68.75")
        self.assertEqual(r["totals"]["meets_margin_and_votes"], ["B"])

    def test_scoring_guide_matches_the_rubric(self):
        guide = (SKILL / "references/rubric.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| ([A-Z]\d\d)( ★)? \| (\d+) \|", guide, flags=re.M)
        self.assertEqual([(key, int(w)) for key, star, w in rows],
                         [(r["id"], r["weight"]) for r in self.rubric["items"]])
        self.assertEqual([key for key, star, w in rows if star], self.rubric["aggregation"]["required_items"])
        self.assertEqual(sum(int(w) for key, star, w in rows), 100)

    def test_template_is_a_checkable_paper(self):
        args = ["--root", SKILL / "assets", "--tex", "manuscript.tex", "--brief"]
        out = subprocess.run([sys.executable, "-IBS", SKILL/"scripts/papercheck.py", *args],
                             cwd=self.root, capture_output=True, check=True, timeout=10)
        r = json.loads(out.stdout)
        self.assertEqual(r["verdict"], "no_findings")
        self.assertEqual(r["counts"]["statements"], 1)
        self.assertEqual(r["counts"]["displays"], 3)
