"""Offline forward checks. Only read bundled examples and files in a disposable test root."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "skills" / "research-paper-writing"
sys.path.insert(0, str(ROOT / "scripts"))
import papercheck as pc


class Manuscript(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for f in ("intervals.tex", "intervals.json"):
            (self.root / f).write_bytes((ROOT / "examples" / f).read_bytes())
        self.src = (self.root / "intervals.tex").read_text()
        self.info = json.loads((self.root / "intervals.json").read_bytes())

    def put(self, n, s):
        (self.root / n).write_bytes(s.encode() if isinstance(s, str) else pc.encode(s))

    def runcheck(self, *args):
        return pc.run(["--root", str(self.root), *args])

    def doc(self, *args):
        return self.runcheck("--tex", "intervals.tex", "--map", "intervals.json", *args)

    def basic(self, s, *args):
        self.put("draft.tex", s)
        return self.runcheck("--tex", "draft.tex", *args)

    def keys(self, r):
        return {x["code"] for x in r["findings"]}

    def test_example(self):
        r = self.doc()
        self.assertEqual(r["findings"], [])
        self.assertEqual(set(r["index"]["statements"]), {"lem:prefix", "thm:schedule"})
        self.assertEqual(len(r["index"]["labels"]), 6)
        self.assertNotIn(str(self.root), json.dumps(r))

    def test_reproducible(self):
        a = self.doc()
        b = self.doc()
        self.assertEqual(pc.encode(a), pc.encode(b))
        self.put("prior.json", a)
        checked = self.doc("--baseline", "prior.json")
        self.assertEqual(checked["changes"]["files"], [])
        self.assertEqual(checked["index_sha256"], a["index_sha256"])

    def test_unknown_citation_and_label(self):
        r = self.basic(r"\Cref{a,b}\label{a}\citep[see][p. 7]{x,y}\bibitem{x}")
        self.assertEqual(self.keys(r), {"unknown_label", "unknown_bibkey"})
        self.assertEqual(r["errors"], 2)

    def test_bibliography(self):
        self.put("refs.bib", "@article{a, title={An example}}\n@book{b, year=1234}\n")
        r = self.basic(r"\addbibresource{refs.bib}\parencite{a,b}\nocite{*}", "--bib", "refs.bib")
        self.assertFalse(r["findings"])

    def test_duplicate_keys(self):
        self.put("works.bib", "@misc{key,}\n")
        r = self.basic(r"\label{x}\label{x}\bibitem[Ref]{key}", "--bib", "works.bib")
        self.assertEqual(self.keys(r), {"duplicate_label", "duplicate_bibkey"})

    def test_masks(self):
        r = self.basic(r"""An escaped \% still permits \label{one}. % \ref{bad}
\verb|\cite{bad}| \ref{one}
\begin{verbatim}
\ref{bad}
\end{verbatim}
\begin{comment}\cite{bad}\end{comment}
\begin{lstlisting}\label{one}\end{lstlisting}""")
        self.assertFalse(r["findings"])

    def test_unlisted_input_never_read(self):
        self.put("ignored.tex", r"\label{secret}")
        r = self.basic(r"\input{ignored} \ref{secret}")
        self.assertEqual(self.keys(r), {"unlisted_source", "unknown_label"})
        self.assertEqual(set(r["index"]["files"]), {"draft.tex"})
        r = self.basic(r"\input{ignored} \ref{secret}", "--tex", "ignored.tex")
        self.assertFalse(r["findings"])

    def test_dynamic(self):
        r = self.basic(r"\cite{\macro}\ref{eq:\arabic{count}}\input other")
        self.assertIn("dynamic_or_missing_argument", self.keys(r))

    def test_statement(self):
        r = self.basic(
            r"\newtheorem{local}{Local}\begin{local}\label{a}X\end{local}\begin{lemma}Y\end{lemma}"
        )
        self.assertIn("a", r["index"]["statements"])
        self.assertEqual(self.keys(r), {"unlabelled_statement"})

    def test_unmatched_environment(self):
        r = self.basic(r"\end{lemma}\begin{theorem}\label{thm:a}X")
        self.assertEqual(self.keys(r), {"unmatched_theorem_end", "unmatched_theorem_begin"})

    def test_aux_number(self):
        self.put("paper.aux", r"\newlabel{key}{{10}{5}{text}{theorem.10}{}}")
        r = self.basic(r"\label{key}", "--aux", "paper.aux")
        self.assertEqual(r["index"]["numbers"], {"key": "10"})
        self.assertFalse(r["findings"])
        self.put("base.json", r)
        self.put("paper.aux", r"\newlabel{key}{{11}{5}}")
        s = self.basic(r"\label{key}", "--aux", "paper.aux", "--baseline", "base.json")
        self.assertEqual(s["changes"]["renumbered"], ["key"])

    def test_aux_out_of_step(self):
        self.put("x.aux", r"\newlabel{wrong}{{2}{2}}")
        s = self.basic(r"\label{current}", "--aux", "x.aux")
        self.assertEqual(self.keys(s), {"no_literal_aux_number", "aux_only_label"})

    def test_log(self):
        self.put(
            "x.log",
            r"""! Undefined control sequence.
LaTeX Warning: Citation 'aaa' on page 2 undefined on input line 47.
Overfull \hbox (12.0pt too wide)
LaTeX Warning: Label(s) may have changed. Rerun to get cross-references right.
Missing character: There is no A in font F.
pdfTeX warning (ext4): destination with the same identifier""",
        )
        r = self.doc("--log", "x.log")
        self.assertEqual(
            self.keys(r), {"tex_error", "unresolved_reference", "overflow", "rerun", "glyph", "anchor"}
        )
        self.assertEqual(r["errors"], 2)

    def test_pdf_only_binds_bytes(self):
        self.put("sample.pdf", "%PDF-1.4\n%%EOF\n")
        r = self.doc("--pdf", "sample.pdf")
        self.assertEqual(r["index"]["files"]["sample.pdf"]["role"], "pdf")
        self.assertIn("rendering", r["limits"])
        self.put("sample.pdf", "not a PDF")
        with self.assertRaises(ValueError):
            self.doc("--pdf", "sample.pdf")

    def test_file_permissions_and_links(self):
        target = self.root / "intervals.tex"
        for p in ("../escape.tex", str(target), "sub/../intervals.tex", "cowork/entry.tex"):
            with self.subTest(p=p), self.assertRaises(ValueError):
                self.runcheck("--tex", p)
        (self.root / "link.tex").symlink_to(target)
        with self.assertRaises(ValueError):
            self.runcheck("--tex", "link.tex")
        os.link(target, self.root / "copy.tex")
        with self.assertRaises(ValueError):
            self.doc()

    def test_mixed_inputs(self):
        x = pc.Inputs(self.root)
        x.read("intervals.tex", "tex")
        with self.assertRaises(ValueError):
            x.read("intervals.tex", "tex")
        self.put("intervals.tex", self.src.replace("signed", "simple"))
        with self.assertRaisesRegex(ValueError, "changed"):
            x.finish()

    def test_duplicate_map_key(self):
        self.put("intervals.json", '{"claims":{},"claims":{}}')
        with self.assertRaisesRegex(ValueError, "duplicate JSON"):
            self.doc()

    def test_bad_map(self):
        self.info["claims"]["schedule"]["depends"] = ["prefix", "prefix"]
        self.put("intervals.json", self.info)
        with self.assertRaises(ValueError):
            self.doc()

    def test_equation_propagates(self):
        self.put("prior.json", self.doc())
        self.put("intervals.tex", self.src.replace("F(0)=0", "F(0)=1"))
        r = self.doc("--baseline", "prior.json")
        self.assertEqual(r["changes"]["review_claims"], ["choice", "schedule"])
        self.assertEqual(r["changes"]["displays"], ["eq:choice"])
        self.assertEqual(r["changes"]["outside_blocks"], [])

    def test_cite_with_ref(self):
        r = self.basic(r"\cite[cf. \ref{missing}]{x}\bibitem{x}")
        self.assertEqual(self.keys(r), {"unknown_label"})

    def test_nocite_key_is_checked_but_not_counted(self):
        self.put(
            "intervals.tex",
            self.src.replace(r"\cite[slides 7--10 and 17--18]{wayne}", r"\nocite{wayne}"),
        )
        r = self.doc()
        self.assertIn("bibliography_only", self.keys(r))
        self.assertEqual(r["index"]["cited"], [])
        self.assertEqual(self.keys(self.basic(r"\nocite{unknown}")), {"unknown_bibkey"})

    def test_reading_order(self):
        self.put("a.tex", "We call this Signal.")
        self.put("b.tex", "Use Signal next.")
        self.put(
            "m.json",
            {
                "schema": "paper-map/v1",
                "terms": [{"token": "Signal", "definition": "We call this Signal."}],
            },
        )
        args = ["--map", "m.json"]
        a = self.runcheck("--tex", "a.tex", "--tex", "b.tex", *args)
        self.assertEqual(self.keys(a), set())
        self.put("before.json", a)
        b = self.runcheck("--tex", "b.tex", "--tex", "a.tex", *args, "--baseline", "before.json")
        self.assertNotEqual(a["index_sha256"], b["index_sha256"])
        self.assertEqual(b["changes"]["files"], [])
        self.assertTrue(b["changes"]["order_changed"])
        self.assertIn("possible_early_use", self.keys(b))

    def test_unlabelled_theorem_keeps_location(self):
        a = r"\newtheorem*{main}{Theorem A}\begin{main}Exists\end{main}"
        anchor = "@stmt:1:main:1"
        self.info["claims"] = {
            "root": {
                "label": anchor,
                "depends": [],
                "spec": {"quantifier": "some"},
                "support": "paper",
                "evidence": "claim text",
            }
        }
        self.info.pop("terms")
        self.info.pop("agreements")
        self.put("m.json", self.info)
        first = self.basic(a, "--map", "m.json")
        self.assertIn(anchor, first["index"]["statements"])
        self.put("prev.json", first)
        next_ = self.basic(a.replace("Exists", "Every"), "--map", "m.json", "--baseline", "prev.json")
        self.assertEqual(next_["changes"]["review_claims"], ["root"])
        self.assertEqual(next_["errors"], 0)

    def test_nested_multiple_equations(self):
        s = r"\begin{theorem}\label{main}\begin{align}x\label{eq:x}\\y\label{eq:y}\end{align}\end{theorem}"
        r = self.basic(s)
        self.assertEqual(set(r["index"]["displays"]), {"eq:x", "eq:y"})
        self.assertEqual(set(r["index"]["statements"]), {"main"})

    def test_spec_and_reverse_closure(self):
        self.put("prior.json", self.doc())
        self.info["claims"]["prefix"]["spec"]["domain"] = "zero duration allowed"
        self.put("intervals.json", self.info)
        r = self.doc("--baseline", "prior.json")
        self.assertEqual(r["changes"]["spec_fields"], {"prefix": ["domain"]})
        self.assertEqual(r["changes"]["review_claims"], ["choice", "prefix", "schedule"])

    def test_removed_claim_is_not_forgotten(self):
        self.put("prior.json", self.doc())
        del self.info["claims"]["prefix"]
        self.put("intervals.json", self.info)
        r = self.doc("--baseline", "prior.json")
        self.assertIn("unmapped_dependency", self.keys(r))
        self.assertEqual(r["changes"]["review_claims"], ["choice", "prefix", "schedule"])

    def test_cycle(self):
        self.info["claims"]["prefix"]["depends"] = ["schedule"]
        self.put("intervals.json", self.info)
        self.assertIn("dependency_cycle", self.keys(self.doc()))

    def test_limited_scope_is_flagged(self):
        self.info["claims"]["prefix"]["support"] = "finite"
        self.put("intervals.json", self.info)
        r = self.doc()
        self.assertEqual(sum(i["code"] == "review_scope_transfer" for i in r["findings"]), 2)
        self.assertEqual(r["verdict"], "review")

    def test_bridge_requires_reader(self):
        claim = self.info["claims"]["choice"]
        claim["support"] = "formal"
        self.put("intervals.json", self.info)
        self.assertIn("incomplete_formal_map", self.keys(self.doc()))
        claim["lean"] = {
            "declaration": "Example.choice",
            "revision": "demo",
            "covers": "recurrence",
            "bridge": "check ordering",
            "remaining": "runtime",
        }
        self.put("intervals.json", self.info)
        self.assertEqual(self.keys(self.doc()), {"verify_lean_bridge"})

    def test_critical_text_in_appendix(self):
        self.put(
            "m.json",
            {"schema": "paper-map/v1", "agreements": [{"labels": ["a", "b"], "fragments": ["i < n"]}]},
        )
        a = r"\begin{lemma}\label{a}i < n\end{lemma}\appendix\begin{lemma}\label{b}i \le n\end{lemma} i < n"
        self.assertEqual(self.keys(self.basic(a, "--map", "m.json")), {"check_restatement"})

    def test_copy_edit_is_not_full_clearance(self):
        self.put("prior.json", self.doc())
        self.put("intervals.tex", self.src.replace("A schedule omitting", "Any schedule omitting"))
        r = self.doc("--baseline", "prior.json")
        self.assertEqual(r["changes"]["review_claims"], [])
        self.assertEqual(r["changes"]["outside_blocks"], ["intervals.tex"])
        self.assertIn("review_outside_blocks", self.keys(r))

    def test_broken_baseline(self):
        old = self.doc()
        old["index"]["terms"] = {}
        self.put("modified.json", old)
        with self.assertRaises(ValueError):
            self.doc("--baseline", "modified.json")

    def test_missing_definition_and_evidence(self):
        self.info["claims"]["prefix"]["evidence"] = ""
        self.info["terms"][0]["definition"] = "Unknown p(i)"
        self.put("intervals.json", self.info)
        self.assertEqual(
            self.keys(self.doc()), {"evidence_or_gap_missing", "definition_not_unique_or_missing"}
        )

    def test_does_not_execute_tex(self):
        r = self.basic(r"\input{foreign}\immediate\write18{touch should-not-exist}\label{t}")
        self.assertEqual(self.keys(r), {"unlisted_source"})
        self.assertFalse((self.root / "should-not-exist").exists())

    def test_exit_codes(self):
        self.put("bad.tex", r"\ref{unknown}")
        for file, code in [("intervals.tex", 0), ("bad.tex", 1), ("missing.tex", 2)]:
            cp = subprocess.run(
                [
                    sys.executable,
                    "-BI",
                    ROOT / "scripts/papercheck.py",
                    "--root",
                    self.root,
                    "--tex",
                    file,
                ],
                cwd=self.root,
                capture_output=True,
                check=False,
                timeout=15,
            )
            self.assertEqual(cp.returncode, code)
            if code != 2:
                self.assertIn("verdict", json.loads(cp.stdout))
            else:
                self.assertFalse(cp.stdout)


if __name__ == "__main__":
    unittest.main()
