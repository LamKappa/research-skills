"""Exercise the teaching manuscript and the optional mathematical review profile."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "skills" / "research-paper-writing"
sys.path.insert(0, str(ROOT / "scripts"))
import papercheck as pc

import panel


class Examples(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name).resolve()
        for rel in ("examples/midpoint.tex", "examples/midpoint.json", "assets/panel-math.json"):
            (self.base / Path(rel).name).write_bytes((ROOT / rel).read_bytes())
        self.paper = self.base / "midpoint.tex"
        self.source = self.paper.read_text()
        self.rule = json.loads((self.base / "panel-math.json").read_text())
        self.args = [
            "--root",
            str(self.base),
            "--tex",
            "midpoint.tex",
            "--map",
            "midpoint.json",
            "--english",
        ]

    def test_proof_only_edit(self):
        old = pc.run(self.args)
        self.assertFalse(old["findings"])
        self.assertEqual(set(old["index"]["claims"]), {"error", "best"})
        (self.base / "from.json").write_bytes(pc.encode(old))
        self.paper.write_text(self.source.replace("greatest lower bound", "least upper bound"))
        review = pc.run(self.args + ["--baseline", "from.json"])["changes"]
        self.assertFalse(review["statements"] or review["displays"])
        self.assertEqual(review["proofs"], {"error": ["eq:enclosure"]})
        self.assertEqual(review["review_claims"], ["best", "error"])

    def test_unbound_corollary_proof(self):
        old = pc.run(self.args)
        (self.base / "from.json").write_bytes(pc.encode(old))
        self.paper.write_text(self.source.replace("vanishes precisely", "is positive"))
        review = pc.run(self.args + ["--baseline", "from.json"])["changes"]
        self.assertEqual(review["outside_blocks"], ["midpoint.tex"])
        self.assertFalse(review["review_claims"])

    def test_math_rubric(self):
        a, weights = panel.configuration(self.rule)
        self.assertEqual(
            (a["paper_count"], a["reviewer_count"], sum(weights.values())), (2, 4, 100)
        )
        self.assertEqual(set(self.rule["scale"]), set(map(str, a["raw_scores"])))
        self.assertTrue(all(row["test"] and row["anchor_2"] for row in self.rule["items"]))
        self.assertNotEqual(
            self.rule["id"], json.loads((ROOT / "assets/panel.json").read_text())["id"]
        )

    def test_required_and_optional_gaps(self):
        (self.base / "revision.tex").write_text(self.source + "\n")
        args = [
            "--root",
            str(self.base),
            "--rubric",
            "panel-math.json",
            "--paper",
            "A=midpoint.tex",
            "--paper",
            "B=revision.tex",
        ]
        votes = []
        for i in range(4):
            order = "AB" if i % 2 else "BA"
            ballot = panel.evaluate(args + ["--template", f"r{i}", "--order", *order])
            for entry in ballot["papers"]:
                entry.update(status="complete", claim="A constant approximation", coverage="source")
                for row in entry["items"].values():
                    row.update(score=4, loc="p.1", why="synthetic arithmetic", edit="retain")
                if entry["id"] == "A":
                    entry["items"]["P02"]["score"] = 2
            votes.append(ballot)
        result = panel.aggregate(self.rule, votes)
        self.assertEqual(result["positions"], {"A": [2, 2], "B": [2, 2]})
        self.assertEqual(result["totals"]["means"]["A"]["exact"], "94")
        self.assertEqual(result["totals"]["meets_margin_and_votes"], ["B"])
        votes[0]["papers"][0]["items"]["R02"]["score"] = None
        sub = panel.aggregate(self.rule, votes)
        self.assertEqual(sub["common_weight"], 96)
        self.assertIsNotNone(sub["totals"])
        votes[0]["papers"][0]["items"]["S02"]["score"] = None
        self.assertIn("S02", panel.aggregate(self.rule, votes)["missing_required"])


if __name__ == "__main__":
    unittest.main()
