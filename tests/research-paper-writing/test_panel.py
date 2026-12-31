"""Public, synthetic fixtures for optional paired arithmetic and copy binding."""

import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "skills" / "research-paper-writing"
sys.path.insert(0, str(ROOT / "scripts"))
import panel
from papercheck import digest, encode

PAPER_ARGS = ["--paper", "a=a.tex", "--paper", "b=b.tex", "--paper", "z=z.tex"]


class Review(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d = Path(td.name).resolve()
        self.rule = {
            "id": "demo",
            "items": [{"id": k, "weight": w} for k, w in zip("ijk", [3, 2, 1], strict=True)],
            "aggregation": {
                "paper_count": 3,
                "reviewer_count": 3,
                "total_weight": 6,
                "min_weight": 4,
                "spread_review": 3,
                "strict_votes_against_each": 2,
                "opposing_votes_review": 1,
                "raw_scores": [0, 1, 2, 3, 4],
                "stable_item_margin": 0.5,
                "stable_total_margin": 10,
                "required_items": ["i"],
            },
        }
        self.put("r.json", self.rule)
        self.base = ["--root", str(self.d), "--rubric", "r.json", *PAPER_ARGS]
        for k in "abz":
            self.put(k + ".tex", "Draft " + k)
        self.votes = []
        for ix, (order, scores) in enumerate(
            zip(["abz", "bza", "zab"], ["423 344 113", "433 332 143", "431 222 142"], strict=True), 1
        ):
            v = self.issue(f"j{ix}", order)
            for paper in v["papers"]:
                paper.update(status="complete", claim="minimum cost", coverage="all pages")
                x = scores.split()["abz".index(paper["id"])]
                for key, score in zip("ijk", x, strict=True):
                    paper["items"][key].update(score=int(score), loc="p.1", why="read", edit="retain")
            self.votes.append(v)
        self.params = [arg for v in self.votes for arg in ("--vote", v["reviewer"] + ".json")]
        self.save()
        self.pin()

    def issue(self, name, order):
        return panel.evaluate([*self.base, "--template", name, "--order", *order])

    def put(self, n, s):
        (self.d / n).write_bytes(s.encode() if isinstance(s, str) else encode(s))

    def save(self):
        for i, v in enumerate(self.votes, 1):
            self.put(f"j{i}.json", v)

    def pin(self):
        def sha(name):
            return digest((self.d / name).read_bytes())

        self.put(
            "pin.json",
            {
                "files": {x: sha(x) for x in ("r.json", "j1.json", "j2.json", "j3.json")},
                "papers": {x: sha(x + ".tex") for x in "abz"},
            },
        )

    def result(self, *args):
        return panel.evaluate(self.base + self.params + list(args))

    def test_stock_configuration(self):
        r = json.loads((ROOT / "assets/panel.json").read_text())
        a, w = panel.configuration(r)
        self.assertEqual((a["total_weight"], sum(w.values()), len(w)), (100, 100, 27))
        r["groups"][0]["weight"] += 1
        with self.assertRaisesRegex(ValueError, "group totals"):
            panel.configuration(r)

    def test_issued_copy(self):
        v = self.issue("j", "zba")
        self.assertEqual([p["id"] for p in v["papers"]], list("zba"))
        self.assertTrue(all(p["status"] == "incomplete" for p in v["papers"]))
        self.assertEqual(v["papers_sha256"]["z"], digest(b"Draft z"))
        self.assertEqual(v["rubric_sha256"], digest(encode(self.rule)))
        for bad in ("ab", "aba", "abw"):
            with self.assertRaises(ValueError):
                self.issue("j", bad)

    def test_concrete_scores(self):
        r = self.result("--pin", "pin.json")
        s = r["totals"]
        self.assertEqual([s["means"][p]["display"] for p in "abz"], ["81.94", "69.44", "48.61"])
        self.assertEqual(s["meets_margin_and_votes"], ["a"])
        ab = s["pairs"][0]
        self.assertEqual([ab["wins"], ab["ties"], ab["losses"], ab["gap"]["exact"]], [2, 0, 1, "25/2"])
        self.assertTrue(ab["split"])
        self.assertEqual(r["positions"]["a"], [1, 1, 1])
        self.assertTrue(
            r["checked_ballot_bindings"] and r["checked_paper_bytes"] and r["checked_input_pin"]
        )
        self.assertFalse(self.result()["checked_input_pin"])

    def test_unrounded_threshold(self):
        for bound, winners in (("12.5", ["a"]), ("12.5000000000000000000001", [])):
            self.put(
                "r.json",
                encode(self.rule)
                .decode()
                .replace('"stable_total_margin": 10', '"stable_total_margin": ' + bound),
            )
            for v in self.votes:
                v["rubric_sha256"] = digest((self.d / "r.json").read_bytes())
            self.save()
            result = self.result()["totals"]
            self.assertEqual(result["highest"], ["a"])
            self.assertEqual(result["meets_margin_and_votes"], winners)
        for value, expect in ((1, "0.01"), (-1, "-0.01"), (199, "1.00"), (-199, "-1.00")):
            self.assertEqual(panel.number(Fraction(value, 200))["display"], expect)

    def test_common_support_only(self):
        p = self.votes[2]["papers"][0]
        p["items"]["j"]["score"] = None
        self.save()
        r = self.result()
        self.assertEqual(r["omitted"], {"j": [["j3", "z"]]})
        self.assertEqual(r["common_weight"], 4)
        self.assertNotIn("j", r["items"])
        self.assertEqual(r["totals"]["by_reader"]["a"][0], "375/4")
        p["items"]["k"]["score"] = None
        self.save()
        self.assertIsNone(self.result()["totals"])

    def test_required_criterion(self):
        self.rule["aggregation"]["min_weight"] = 1
        self.votes[0]["papers"][0]["items"]["i"]["score"] = None
        r = panel.aggregate(self.rule, self.votes)
        self.assertEqual(r["missing_required"], ["i"])
        self.assertIsNone(r["totals"])

    def test_disputes_and_ties(self):
        for v in self.votes:
            for p in v["papers"]:
                for row in p["items"].values():
                    row["score"] = 2
        self.votes[0]["papers"][0]["issues"] = [
            {
                "key": "x",
                "item": "k",
                "level": "X",
                "scope": "main",
                "loc": "p1",
                "argument": "counterexample",
            }
        ]
        r = panel.aggregate(self.rule, self.votes)
        self.assertEqual(r["totals"]["highest"], list("abz"))
        self.assertFalse(r["totals"]["meets_margin_and_votes"])
        self.assertEqual(r["totals"]["pairs"][0]["ties"], 3)
        self.assertEqual(r["issue_levels"], {"X": 1})
        self.assertTrue(r["adjudication_required"])

    def test_reviewer_order_invariance(self):
        expected = self.result()["totals"]
        for votes in itertools.permutations(self.votes):
            self.assertEqual(panel.aggregate(self.rule, votes)["totals"], expected)

    def test_missing_readers_or_bad_order(self):
        for votes in (self.votes[1:], self.votes[1:] + [self.votes[1]]):
            with self.assertRaises(ValueError):
                panel.aggregate(self.rule, votes)
        self.votes[0]["order"].reverse()
        self.save()
        with self.assertRaisesRegex(ValueError, "reading order"):
            self.result()

    def test_incomplete_or_invalid_fields(self):
        v = self.votes[0]
        p = v["papers"][0]
        row = p["items"]["i"]
        for obj, key, x in [
            (p, "status", "incomplete"),
            (p, "coverage", ""),
            (row, "score", True),
            (row, "score", 3.5),
            (row, "score", -1),
            (row, "score", 5),
            (row, "loc", " "),
            (row, "why", ""),
            (row, "edit", ""),
            (v, "corrections", ["pending"]),
        ]:
            old, obj[key] = obj[key], x
            with self.assertRaises(ValueError):
                panel.aggregate(self.rule, self.votes)
            obj[key] = old

    def test_modified_rubric_same_id_fresh_pin(self):
        self.rule["items"].reverse()
        for i, item in enumerate(self.rule["items"]):
            item["weight"] = 3 - i
        self.put("r.json", self.rule)
        self.pin()
        with self.assertRaisesRegex(ValueError, "changed rubric"):
            self.result("--pin", "pin.json")

    def test_modified_paper_fresh_pin(self):
        self.put("a.tex", "Different manuscript")
        self.pin()
        with self.assertRaisesRegex(ValueError, "manuscript bytes"):
            self.result("--pin", "pin.json")
        with self.assertRaises(ValueError):
            self.result("--pin", "pin.json", "--legacy-unbound")

    def test_cannot_substitute_identical_copies(self):
        self.put("b.tex", "Draft a")
        with self.assertRaisesRegex(ValueError, "duplicate manuscript"):
            self.issue("new", "abz")

    def test_frozen_ballot_changed(self):
        self.votes[2]["papers"][1]["claim"] = "maximum cost"
        self.save()
        with self.assertRaisesRegex(ValueError, "frozen"):
            self.result("--pin", "pin.json")

    def test_legacy_explicit_only(self):
        for v in self.votes:
            del v["rubric_sha256"]
        self.save()
        self.pin()
        with self.assertRaises(ValueError):
            self.result("--pin", "pin.json", "--legacy-unbound")
        for v in self.votes:
            del v["papers_sha256"]
        self.save()
        self.pin()
        for params in ([], ["--legacy-unbound"], ["--pin", "pin.json"]):
            with self.assertRaises(ValueError):
                self.result(*params)
        r = self.result("--legacy-unbound", "--pin", "pin.json")
        self.assertFalse(r["checked_ballot_bindings"])
        self.assertIn("Legacy", r["limits"])

    def test_evidence_paths(self):
        for bad in ("../x.tex", "a.tex", "no.tex"):
            with self.assertRaises((ValueError, OSError)):
                panel.evaluate(self.base + ["--paper", "q=" + bad, *self.params])
        with self.assertRaises(ValueError):
            panel.evaluate(self.base[:-2] + self.params)

    def test_exit_codes(self):
        def cli(code):
            self.save()
            out = subprocess.run(
                [sys.executable, "-BI", ROOT / "scripts/panel.py", *self.base, *self.params],
                cwd=self.d,
                capture_output=True,
                check=False,
                timeout=15,
            )
            self.assertEqual(out.returncode, code, out.stderr)
            if code == 2:
                self.assertFalse(out.stdout)
            else:
                self.assertEqual(json.loads(out.stdout)["totals"] is None, code == 1)

        cli(0)
        self.votes[0]["papers"][0]["items"]["i"]["score"] = None
        cli(1)
        self.votes[0]["papers"][0]["items"]["i"]["score"] = False
        cli(2)
