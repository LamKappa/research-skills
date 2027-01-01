"""Opt-in coverage of class-defined statements and editor-supplied proof anchors."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "skills" / "research-paper-writing"
sys.path.insert(0, str(ROOT / "scripts"))
import papercheck as pc

SOURCE = r"""\begin{lemma}\label{lemma}Either case works.\end{lemma}
\begin{theorem}\label{main}Both bounds hold.\end{theorem}
\begin{corollary}\label{special}In particular ...\end{corollary}
\begin{lemma}\label{other}A separate observation.\end{lemma}
"""
PROOFS = r"""\begin{proof}[Proof of the observation]
This uses the first hypothesis.
\begin{equation}\label{aux}a=b\end{equation}
\end{proof}
\begin{proof}[Proof of Lemma~\ref{lemma}]
% An invisible \end{proof}
\verb|\end{proof}|
Fix an element.
\begin{align}\label{left}
 u&=v\\
 w&=x\label{right}
\end{align}
This completes the argument.
\end{proof}
"""
CHAIN = ["lemma", "main", "special"]


def rows():
    return {
        n: {
            "label": n,
            "depends": deps,
            "support": "paper",
            "evidence": "Proof in the appendix",
            "spec": {"result": n},
        }
        for n, deps in [
            ("lemma", []),
            ("main", ["lemma", "other"]),
            ("special", ["main"]),
            ("other", []),
        ]
    }


class Proofs(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name).resolve()
        self.items = rows()
        self.items["lemma"]["proof_labels"] = ["left"]
        self.items["other"]["proof_labels"] = ["aux"]
        self.src = SOURCE
        self.tail = PROOFS
        self.argv = [
            "--root",
            str(self.d),
            "--tex",
            "text.tex",
            "--tex",
            "appendix.tex",
            "--map",
            "claims.json",
        ]

    def inspect(self, *flags):
        (self.d / "text.tex").write_text(self.src)
        (self.d / "appendix.tex").write_text(self.tail)
        obj = {"schema": "paper-map/v1", "claims": self.items}
        (self.d / "claims.json").write_bytes(pc.encode(obj))
        return pc.run(self.argv + list(flags))

    def snapshot(self, *flags):
        data = self.inspect(*flags)
        self.assertEqual(data["findings"], [])
        (self.d / "old.json").write_bytes(pc.encode(data))
        return data

    def diff(self, *flags):
        return self.inspect("--baseline", "old.json", *flags)["changes"]

    def test_mapped_prose_before_anchor(self):
        self.snapshot()
        self.tail = self.tail.replace("an element", "a positive element")
        r = self.diff()
        self.assertEqual(r["statements"], [])
        self.assertEqual(r["displays"], [])
        self.assertEqual(r["outside_blocks"], ["appendix.tex"])
        self.assertEqual(r["proofs"], {"lemma": ["left"]})
        self.assertEqual(r["review_claims"], CHAIN)

    def test_after_anchor_and_heading(self):
        self.snapshot()
        for frag in ["This completes", "Proof of Lemma", "invisible", "u&=v"]:
            self.tail = PROOFS.replace(frag, frag + " ")
            self.assertEqual(self.diff()["review_claims"], CHAIN)

    def test_distant_and_unrelated(self):
        old = self.snapshot()
        self.tail = "New heading\n" + self.tail
        self.assertEqual(self.diff()["review_claims"], [])
        self.tail = self.tail.replace("first hypothesis", "second hypothesis")
        self.assertEqual(self.diff()["review_claims"], ["main", "other", "special"])
        self.assertNotIn(str(self.d), json.dumps(old))
        self.assertNotIn("Fix an element", json.dumps(old))

    def test_multiple_proofs_and_shared_proofs(self):
        self.items["lemma"]["proof_labels"].append("aux")
        self.items["main"]["proof_labels"] = ["right"]
        self.snapshot()
        self.tail = PROOFS.replace("This uses", "This also uses")
        self.assertEqual(self.diff()["proofs"], {"lemma": ["aux"], "other": ["aux"]})
        self.tail = PROOFS.replace("Fix an", "Fix some")
        self.assertEqual(self.diff()["proofs"], {"lemma": ["left"], "main": ["right"]})

    def test_missing_repeated_outside_incomplete_and_nested(self):
        self.snapshot()
        for bad in [
            r"% \label{left}" + "\n",
            r"\label{left}\label{left}",
            "",
            r"\label{left}\begin{proof}\end{proof}",
        ]:
            with self.subTest(bad=bad):
                self.tail = PROOFS.replace(r"\label{left}", bad)
                if not bad:
                    self.tail += r"\label{left}"
                self.assert_bad_anchor()
        self.tail = PROOFS.rsplit(r"\end{proof}", 1)[0]
        self.assert_bad_anchor()

    def assert_bad_anchor(self):
        result = self.inspect("--baseline", "old.json")
        self.assertIn("unresolved_proof_anchor", [x["code"] for x in result["findings"]])
        self.assertGreater(result["errors"], 0)
        self.assertEqual(result["changes"]["review_claims"], CHAIN)

    def test_cross_file_and_referenced_input(self):
        self.src += r"\begin{proof}\label{cross}"
        self.tail = r"\end{proof}" + self.tail
        self.items["main"]["proof_labels"] = ["cross"]
        self.assertIn("unresolved_proof_anchor", {x["code"] for x in self.inspect()["findings"]})
        self.items.pop("main")
        self.items.pop("special")
        self.src = SOURCE
        self.tail = PROOFS.replace("Fix an element.", r"\input{hidden.tex}")
        (self.d / "hidden.tex").write_bytes(b"\0")
        report = self.inspect()
        self.assertNotIn("hidden.tex", report["index"]["files"])
        self.assertIn("proof_external_content", {x["code"] for x in report["findings"]})

    def test_retired_anchor_and_removed_edge(self):
        self.snapshot()
        del self.items["lemma"]["proof_labels"]
        self.items["main"]["depends"] = ["other"]
        self.assertEqual(self.diff()["review_claims"], CHAIN)

    def test_old_opt_out_reports(self):
        self.items = rows()
        old = self.snapshot()
        self.assertTrue(all("proofs" not in x for x in old["index"]["claims"].values()))
        self.assertNotIn("statement_envs", old["index"])
        self.assertNotIn("proofs", self.diff())
        self.items["lemma"]["proof_labels"] = ["left"]
        self.assertEqual(self.diff()["review_claims"], CHAIN)

    def test_invalid_map(self):
        for row in ("left", ["left", "left"], [1], [""], [], ["x y"], None, {}):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.items["lemma"]["proof_labels"] = row
                self.inspect()

    def test_same_source_exit_codes(self):
        self.snapshot()
        cmd = [sys.executable, "-IB", ROOT / "scripts/papercheck.py", *self.argv]
        r = subprocess.run(cmd, check=False, capture_output=True, timeout=10)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["findings"], [])
        (self.d / "appendix.tex").write_text(PROOFS.replace("{left}", "{changed}"))
        self.assertEqual(
            subprocess.run(cmd, check=False, capture_output=True, timeout=10).returncode, 1
        )

    def test_custom_statement(self):
        self.src = SOURCE.replace("{lemma}", "{satz}").replace(r"\label{satz}", r"\label{lemma}")
        self.tail = PROOFS
        flag = ["--statement-env", "satz"]
        a = self.snapshot(*flag)
        self.assertEqual(a["index"]["statements"]["lemma"]["env"], "satz")
        self.src = self.src.replace("Either", "Neither")
        self.assertEqual(self.diff(*flag)["review_claims"], CHAIN)
        changed = self.inspect("--baseline", "old.json")
        self.assertIn("statement_envs_changed", {x["code"] for x in changed["findings"]})

    def test_custom_star_and_missing(self):
        self.src += r"\begin{fact*}\label{f}Unnumbered\end{fact*}"
        r = self.inspect("--statement-env", "fact", "--statement-env", "satz")
        self.assertEqual(r["index"]["statements"]["f"]["env"], "fact*")
        self.assertIn("unused_statement_env", {x["code"] for x in r["findings"]})

    def test_reject_env_patterns(self):
        for arg in ["", "proof", "align", "foo.*", "a{b}", "a|b", "x" * 100, "X Y"]:
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                self.inspect("--statement-env", arg)


if __name__ == "__main__":
    unittest.main()
