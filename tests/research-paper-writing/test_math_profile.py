"""Public proof-profile compatibility and single review tests."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL=Path(__file__).resolve().parents[2]/"skills"/"research-paper-writing"

class PublicMathProfile(unittest.TestCase):
    def test_bundled_and_explicit_are_equivalent(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            (root/"A.tex").write_bytes((SKILL/"examples/midpoint.tex").read_bytes())
            (root/"rubric.json").write_bytes((SKILL/"assets/panel-math.json").read_bytes())
            base=[sys.executable,"-IB",str(SKILL/"scripts/panel.py"),"--root",str(root),"--single","--paper","A=A.tex"]
            def invoke(flags,mode):
                return json.loads(subprocess.check_output(base+flags+mode))
            blank=invoke(["--math-standard"],["--template","r"])
            self.assertEqual(blank,invoke(["--rubric","rubric.json"],["--template","r"]))
            a=blank["papers"][0]
            a.update(status="complete",claim="Demonstration only",coverage="Synthetic arithmetic")
            self.assertEqual(len(a["items"]),15)
            for x in a["items"].values():
                x.update(score=4,loc="example",why="Synthetic input only",edit="None")
            (root/"vote.json").write_text(json.dumps(blank))
            out=invoke(["--math-standard"],["--vote","vote.json"])
            self.assertEqual(out["common_weight"],100)
            self.assertEqual(out["totals"]["score"]["exact"],"100")
            self.assertEqual(out["bundled_rubric"],"assets/panel-math.json")
            self.assertTrue(out["checked_ballot_bindings"])
