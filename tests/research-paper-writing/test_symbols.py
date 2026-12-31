"""Scope, navigation and change localization. No manuscript compilation."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "skills" / "research-paper-writing"
sys.path.insert(0, str(ROOT / "scripts"))
import papercheck as pc

TERM = {
    "id": "jobs",
    "token": "x",
    "role": "job index",
    "unit": "index",
    "definition": "Let $x$",
    "from": "L",
    "until": "R",
    "retired": ["q"],
}
CLEAN = r"\label{L} Let $x$ count jobs. Use $x$. \label{R}"


class Terms(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()

    def check(self, body, terms=None, second=None, before=None, aux=None, claims=None, brief=False):
        params = ["--root", str(self.root)]

        def add(role, name, value):
            (self.root / name).write_bytes(
                value.encode() if isinstance(value, str) else pc.encode(value)
            )
            params.extend(["--" + role, name])

        add("tex", "main.tex", body)
        if second is not None:
            add("tex", "end.tex", second)
        if terms is not None or claims is not None:
            add(
                "map",
                "contract.json",
                {"schema": "paper-map/v1", "terms": terms or [], "claims": claims or {}},
            )
        if before is not None:
            add("baseline", "before.json", before)
        if aux is not None:
            add("aux", "main.aux", aux)
        return pc.run(params + (["--brief"] if brief else []))

    def codes(self, result):
        return [r["code"] for r in result["findings"]]

    def test_scope_and_hidden_keys(self):
        paper = r"q \label{sec:q} \cite{x} \ref{sec:x} Let $x$ count jobs. Use $x$. \cite{q} \hyperref[sec:q]{page} \crefrange{sec:x}{sec:q} \label{R} q \label{sec:x}\bibitem{x}\bibitem{q}"
        self.assertFalse(self.codes(self.check(paper, [dict(TERM, **{"from": "sec:q"})])))

    def test_no_use_in_label(self):
        r = self.check(CLEAN.replace("Use $x$.", r"\label{thm:x}"), [TERM])
        self.assertEqual(self.codes(r), ["no_later_literal_use"])

    def test_visible_notes_and_link_text(self):
        r = self.check(
            CLEAN.replace("Let", r"\cite[using $x$]{key} Let").replace("Use", r"\hyperref[L]{q} Use")
            + r"\bibitem{key}",
            [TERM],
        )
        self.assertCountEqual(self.codes(r), ["retired_notation", "possible_early_use"])

    def test_retired_location_across_files(self):
        r = self.check(
            "q\n" + r"\label{L} Let $x$ count jobs. Use $x$.",
            [TERM],
            r"""\verb|q| % q
$q$ \label{R}""",
        )
        self.assertEqual(self.codes(r), ["retired_notation"])
        self.assertEqual(r["findings"][0]["at"], "end.tex:2")

    def test_compound_tokens(self):
        row = dict(TERM, retired=["p(i)", "o_i"])
        paper = CLEAN.replace("Use", r"Compute $\exp(i)$ and $\rho_i$. Use")
        self.assertFalse(self.codes(self.check(paper, [row])))
        self.assertEqual(
            self.codes(self.check(paper.replace("Use", "$p(i),o_i$. Use"), [row])),
            ["retired_notation"] * 2,
        )

    def test_adjacent_vs_overlapping_roles(self):
        paper = CLEAN + r" Fix $x$. Pay $x$. \label{S}"
        row = dict(TERM, id="price", role="price", unit="USD", definition="Fix $x$", until="S")
        self.assertFalse(self.codes(self.check(paper, [TERM, dict(row, **{"from": "R"})])))
        self.assertIn("overlapping_roles", self.codes(self.check(paper, [TERM, row])))

    def test_wrong_scope(self):
        for end, code in [("L", "inverted_scope"), ("lost", "missing_scope_label")]:
            self.assertEqual(self.codes(self.check(CLEAN, [dict(TERM, until=end)])), [code])
        self.assertIn("inverted_scope", self.codes(self.check(r"\label{R}\label{L}", [TERM])))

    def test_invalid_extension(self):
        for override in ({"role": ""}, {"unit": None}, {"retired": ["x"]}, {"form": "L"}):
            with self.assertRaises(ValueError):
                self.check(CLEAN, [{**TERM, **override}])
        self.assertIn("duplicate_term", self.codes(self.check(CLEAN, [TERM, TERM])))

    def test_change_unit(self):
        old = self.check(CLEAN, [TERM])
        new = self.check(CLEAN, [dict(TERM, unit="seconds")], before=old)
        self.assertEqual(new["changes"]["terms"], ["@term:jobs"])

    def test_navigation(self):
        r = self.check(r"\hyperref[one]{see \ref{two}}\Crefrange{three}{four}\label{one}\label{three}")
        self.assertCountEqual([x["item"] for x in r["findings"]], ["two", "four"])
        self.assertEqual(r["index"]["referenced"], ["four", "one", "three", "two"])
        self.assertEqual(self.codes(self.check(r"\hyperref[\foo]{x}")), ["nonliteral_navigation"])

    def test_citation_order_and_page(self):
        v1 = r"Use \cite[p. 2]{a}. Compare \cite{b}.\bibitem{a}\bibitem{b}"
        old = self.check(v1)
        for v2 in (
            v1.replace("2", "3"),
            v1.replace("{a}. Compare \\cite{b}", "{b}. Compare \\cite{a}"),
        ):
            r = self.check(v2, before=old)
            self.assertEqual(r["changes"]["citation_key_changes"], [])
            self.assertEqual(r["changes"]["citation_use_files"], ["main.tex"])
            self.assertIn("review_citation_uses", self.codes(r))
        self.assertFalse(self.check("\n\n" + v1, before=old)["changes"]["citation_use_files"])
        self.assertIn("unsupported_multi_citation", self.codes(self.check(r"\cites{a}{z}\bibitem{a}")))

    def test_literal_block_body_and_dependency(self):
        row = {
            "label": "a",
            "support": "paper",
            "spec": {"value": "min"},
            "depends": [],
            "evidence": "proof",
        }
        items = {"root": row, "use": dict(row, label="b", depends=["root"])}

        def check(text, before=None):
            return self.check(
                r"\begin{lemma}\label{a}"
                + text
                + r"\end{lemma}\begin{theorem}\label{b}Y\end{theorem}",
                claims=items,
                before=before,
            )

        for body, changed in [
            (r"\verb|min|", r"\verb|max|"),
            (r"$10\%$", "$10  $"),
            (r"\begin{lstlisting}min(A)\end{lstlisting}", r"\begin{lstlisting}max(A)\end{lstlisting}"),
        ]:
            diff = check(changed, check(body))["changes"]
            self.assertEqual(diff["statements"], ["a"])
            self.assertEqual(diff["review_claims"], ["root", "use"])
            self.assertFalse(diff["outside_blocks"])
        diff = self.check(r"\verb|1|", before=self.check(r"\verb|0|"))["changes"]
        self.assertEqual(diff["outside_blocks"], ["main.tex"])

    def test_page_is_not_number(self):
        old = self.check(CLEAN, aux=r"\newlabel{L}{{1}{ii}{Title}{key}{}}")
        new = self.check(CLEAN, aux=r"\newlabel{L}{{1}{3}{Title}{key}{}}", before=old)
        self.assertEqual(new["changes"]["page_changes"], ["L"])
        self.assertEqual(new["changes"]["renumbered"], [])
        self.assertEqual(new["index"]["pages"]["L"], "3")

    def test_brief_cannot_be_baseline(self):
        full = self.check(CLEAN)
        brief = self.check(CLEAN, brief=True)
        self.assertNotIn("index", brief)
        self.assertEqual(brief["counts"]["labels"], 2)
        self.assertEqual(full["index_sha256"], brief["index_sha256"])
        with self.assertRaises(ValueError):
            self.check(CLEAN, before=brief)

    def test_old_index_is_flagged(self):
        old = self.check(CLEAN)
        for key in ("slice_mode", "citation_uses"):
            old["index"].pop(key)
        old["index_sha256"] = pc.digest(pc.encode(old["index"]))
        r = self.check(CLEAN, before=old)
        self.assertIn("old_fingerprint_rebuild_baseline", self.codes(r))
