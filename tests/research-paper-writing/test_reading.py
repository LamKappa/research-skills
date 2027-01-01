"""Offline regressions for punctuation, term roles and literal TeX traces."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "skills" / "research-paper-writing"
sys.path.insert(0, str(ROOT / "scripts"))
import papercheck as pc

DOT = "display_period_before_continuation"


class Reading(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def check(self, src, *symbols, terms=None, english=True, brief=False, extra=()):
        args = ["--root", str(self.root)]
        if isinstance(src, str):
            src = [src]
        for i, body in enumerate(src):
            name = f"a{i}.tex"
            (self.root / name).write_text(body)
            args += ["--tex", name]
        if terms is not None:
            (self.root / "map.json").write_bytes(pc.encode({"schema": "paper-map/v1", "terms": terms}))
            args += ["--map", "map.json"]
        if english:
            args += ["--english"]
        if brief:
            args += ["--brief"]
        for t in symbols:
            args += ["--trace-symbol", t]
        return pc.run([*args, *extra])

    def positions(self, r, code=DOT):
        return [v["at"] for v in r["findings"] if v["code"] == code]

    def tally(self, r):
        return {k: v["hits"] for k, v in r["reading"]["symbols"].items()}

    def term(self, **kw):
        return {
            "id": "load",
            "token": "q_i",
            "definition": "Let $q_i$",
            "role": "mass",
            "unit": "kg",
            "from": "A",
            "until": "B",
            **kw,
        }

    def test_continuation_exact_positions(self):
        r = self.check("One has\n\\[\n x=y.\n\\]\nwhere $y>0$.")
        self.assertEqual(self.positions(r), ["a0.tex:3"])
        self.assertEqual(r["findings"][0]["item"], "where at a0.tex:5")
        self.assertEqual(r["reading"]["english_displays"], 1)
        self.assertEqual(r["errors"], 0)
        self.assertEqual(r["verdict"], "review")

    def test_minimal_changes_only(self):
        a = r"""Choose the vectors
\[ (0,1),(1,0). \]
with respective weights $1,3$.
The sum
\[ 1+3 \]
is positive. Assign
\[ \max(1,2). \]
where the second argument is the load.
The value is
\[ 2. \]
Here the second entry wins."""
        self.assertEqual(self.positions(self.check(a)), ["a0.tex:2", "a0.tex:7"])
        clean = a.replace("1,0).", "1,0),").replace("1,2).", "1,2),")
        self.assertFalse(self.check(clean)["findings"])

    def test_independent_sentences(self):
        for suffix in (
            "Where is its maximum?",
            "With this definition the proof is complete.",
            r"\par where the next paragraph begins.",
            "\n\nwhere is a keyword.",
            "whereas",
            r"\section{With weights}",
        ):
            with self.subTest(suffix=suffix):
                self.assertFalse(self.check(r"\[x=y.\]" + suffix)["findings"])

    def test_formula_subject_predicate(self):
        for text in (
            "is bounded.",
            "are equal.",
            "gives an upper bound.",
            "implies the claim.",
            "yields the estimate.",
        ):
            with self.subTest(continuation=text):
                self.assertEqual(
                    len(self.positions(self.check(r"The expression \[ x. \] " + text))), 1
                )
                self.assertFalse(self.check(r"The expression \[x\] " + text)["findings"])

    def test_display_environments(self):
        for env in (
            "equation",
            "equation*",
            "displaymath",
            "align",
            "align*",
            "gather",
            "multline*",
            "flalign",
            "alignat*",
        ):
            with self.subTest(env=env):
                start = r"\begin{" + env + "}"
                end = r"\end{" + env + "}"
                a = start + r"x=y.\label{a}" + end + " % done\n% comment\nfor\neach $x$."
                r = self.check(a)
                self.assertEqual(self.positions(r), ["a0.tex:1"])
                self.assertEqual(r["findings"][0]["item"], "for each at a0.tex:3")

    def test_aligned_inside_display(self):
        a = r"""\[
  \begin{aligned}
   x&=1\\
    &=y.\tag{\text{Case 2}}
  \end{aligned}
\]\label{a}
with $y$ fixed."""
        self.assertEqual(self.positions(self.check(a)), ["a0.tex:4"])

    def test_inline_is_not_a_display(self):
        r = self.check(r"$x.$ where \(x.\) with \begin{math}x.\end{math} where")
        self.assertFalse(r["findings"])
        self.assertEqual(r["reading"]["english_displays"], 0)

    def test_invisible_delimiters(self):
        for space in ("", "  ", "\n", " % line\n"):
            for cmd in (r"\right", r"\left", r"\middle"):
                with self.subTest(cmd=cmd, space=space):
                    self.assertFalse(
                        self.positions(self.check(r"\[f" + cmd + space + r".\] where $x$."))
                    )
        self.assertTrue(self.positions(self.check(r"\[\left(x\right).\] where $x$.")))

    def test_no_text_across_visible_code(self):
        a = r"""\[z.\]\verb|test| where $z$ is fixed.
\verb|\[x.\] where|
\begin{lstlisting}
\[x.\] with
\end{lstlisting}
\begin{verbatim}
$$w.$$ for
\end{verbatim}
% \[x.\] where"""
        r = self.check(a, "x", "w")
        self.assertFalse(r["findings"])
        self.assertEqual(self.tally(r), {"x": 0, "w": 0})

    def test_skip_linebreak_and_ellipsis(self):
        r = self.check(r"Title\\[3pt] Version 1.0. \[1,2,...\] with dots.")
        self.assertEqual(r["reading"]["english_displays"], 1)
        self.assertFalse(r["findings"])

    def test_dollar_pairs_do_not_hide_the_next_equation(self):
        for first in (r"$q_i$$q_i$", r"$q_i$ $q_i$", r"\(q_i\)\(q_i\)"):
            r = self.check(first + "\n" + r"\begin{equation}nq_i.\end{equation} where $n=2$.", "q_i")
            self.assertEqual(self.positions(r), ["a0.tex:2"])
            self.assertEqual(self.tally(r), {"q_i": 3})

    def test_double_dollars(self):
        r = self.check(r"Costs \$5. $$ a+b. $$ which is positive.", "a")
        self.assertEqual(self.positions(r), ["a0.tex:1"])
        self.assertEqual(self.tally(r), {"a": 1})

    def test_files_do_not_complete_sentences(self):
        r = self.check([r"\[x.\]", "where $x$ is fixed."])
        self.assertFalse(r["findings"])

    def test_opt_in_and_old_baseline(self):
        a = r"\begin{equation}\label{a}z=x.\end{equation} where $x=1$."
        full = self.check(a, english=False)
        self.assertNotIn("reading", full)
        (self.root / "old.json").write_bytes(pc.encode(full))
        r = self.check(a, "x", extra=["--baseline", "old.json"])
        self.assertEqual(full["index_sha256"], r["index_sha256"])
        self.assertFalse(r["changes"]["files"])
        self.assertEqual(self.positions(r), ["a0.tex:1"])
        self.assertEqual(self.positions(self.check(a, "x", english=False)), [])

    def test_trace_control_words(self):
        a = r"\label{sec:h} Here h and \ref{sec:h}. $\theta+\vartheta+\theta_i+\theta_{i}+\hat{x}$"
        self.assertEqual(
            self.tally(self.check(a, "h", r"\theta", r"\theta_i")),
            {"h": 0, r"\theta": 1, r"\theta_i": 2},
        )

    def test_trace_spelled_products(self):
        r = self.check(r"$d_iR_i^S + R_{i}^{S}d_i+R_j^S+R_i+R_i^T+r_i^S$", "R_i^S", "R_i", "d_i")
        self.assertEqual(self.tally(r), {"R_i^S": 2, "R_i": 1, "d_i": 2})

    def test_trace_distinguishes_primes_and_indices(self):
        r = self.check(r"$m_i+m_{i+1}+m'+m+nm+m^2+m_i'$", "m", "m_i", "m'")
        self.assertEqual(self.tally(r), {"m": 2, "m_i": 1, "m'": 1})

    def test_styled_names(self):
        symbols = [r"\mathcal{F}", r"\mathbf{x}", r"\mathrm{OPT}", "F", "x", "P"]
        r = self.check(r"$\mathbf{x}\in\mathcal{F}, \quad\mathrm{OPT}(\mathbf{x})$", "y", *symbols)
        self.assertEqual(self.tally(r), dict(zip(symbols, [1, 2, 1, 0, 0, 0], strict=True)) | {"y": 0})

    def test_intertext_and_nested_math(self):
        s = r"""\begin{align*}
  q_i &= 1\\
  \intertext{The height has changed.}
  q_i &= 2\\
  \shortintertext{with hidden height}
  y &= \text{for $q_i$ jobs}
\end{align*}
$\text{not the height}+\operatorname{height}(y)$"""
        r = self.check(s, "q_i", "h", "y")
        self.assertEqual(self.tally(r), {"q_i": 3, "h": 0, "y": 2})

    def test_no_array_column_letters(self):
        r = self.check(r"\[\begin{array}{rcl}x&=&4\end{array}\]", "r", "c", "l", "x")
        self.assertEqual(self.tally(r), {"r": 0, "c": 0, "l": 0, "x": 1})

    def test_label_arguments_and_section_counts(self):
        a = r"""\section{Heading}\label{sec:h}
$h$ twice $h$, \eqref{sec:h}
\subsection{Next}
$\beta+h$
% h"""
        r = self.check([a, r"\[h\]"], "h", english=False)
        t = r["reading"]["symbols"]["h"]
        self.assertEqual(t["hits"], 4)
        self.assertEqual(
            [(v["file"], v["section_line"], v["lines"], v["count"]) for v in t["sections"]],
            [("a0.tex", 1, [2], 2), ("a0.tex", 3, [4], 1), ("a1.tex", 1, [1], 1)],
        )
        self.assertNotIn(
            "lines", self.check(a, "h", brief=True)["reading"]["symbols"]["h"]["sections"][0]
        )

    def test_safe_input_and_literal_regex(self):
        self.assertEqual(self.tally(self.check("$a+b$", "a+b", "a.*b")), {"a+b": 1, "a.*b": 0})
        for symbols in ([""], ["d d"], ["x", "x"], ["x" * 97], [str(j) for j in range(17)]):
            with self.assertRaises(ValueError):
                self.check("$x$", *symbols)

    def test_map_matches_trace_in_products(self):
        r = self.check(
            r"\label{A} Let $q_i$ be the load. Then $nq_i$ is positive. \label{B}",
            "q_i",
            terms=[self.term()],
        )
        self.assertEqual(r["verdict"], "no_findings")
        self.assertEqual(self.tally(r), {"q_i": 2})

    def test_two_declared_roles_and_unassigned_use(self):
        tex = [
            r"\label{A} Let $q_i$ vary. Use $q_i$.",
            r"\label{B} Fix $q_i$. Now $q_i$. \label{C} $q_i$",
        ]
        r = self.check(
            tex,
            "q_i",
            terms=[
                self.term(),
                self.term(
                    id="time",
                    definition="Fix $q_i$",
                    role="time",
                    unit="s",
                    **{"from": "B", "until": "C"},
                ),
            ],
        )
        self.assertFalse(r["findings"])
        self.assertEqual(
            [(z["declared_ids"], z["count"]) for z in r["reading"]["symbols"]["q_i"]["sections"]],
            [(["load"], 2), (["time"], 2), ([], 1)],
        )

    def test_ledger_wording_scoped(self):
        s = r"""$q_i$ be a time
\label{A} Let $q_i$ be a time. Use $q_i$.
Here $q_i$ be a
 time. % $q_i$ be a time
\verb|$q_i$ be a time|
$q_i$ be a timescale.
\label{B} $q_i$ be a time"""
        r = self.check(s, terms=[self.term(avoid_phrases=["$q_i$ be a time"])])
        self.assertEqual(self.positions(r, "check_term_wording"), ["a0.tex:2", "a0.tex:3"])
        self.assertNotIn("be a time", json.dumps(r))

    def test_no_wording_across_boundaries(self):
        for gap in ("\n\n", r"\verb|or not|", r"\begin{verbatim}ignored\end{verbatim}"):
            r = self.check(
                r"\label{A} Let $q_i$ " + gap + r" be a time. Use $q_i$. \label{B}",
                terms=[self.term(avoid_phrases=["$q_i$ be a time"])],
            )
            self.assertFalse(r["findings"])
        r = self.check(
            [r"\label{A} Let $q_i$", "be a time. Use $q_i$. " + r"\label{B}"],
            terms=[self.term(avoid_phrases=["$q_i$ be a time"])],
        )
        self.assertFalse(r["findings"])

    def test_validation_of_wording(self):
        for phrases in (
            "word",
            ["bad"],
            ["$q_i$"],
            ["q_i"],
            [False],
            ["q_i in a term"] * 13,
            ["q_i" + " e" * 120],
        ):
            with self.assertRaises(ValueError):
                self.check(
                    r"\label{A} Let $q_i$ vary. Use $q_i$. \label{B}",
                    terms=[self.term(avoid_phrases=phrases)],
                )

    def test_known_phrase_in_real_cli(self):
        r = self.check(r"\[z.\] where $z$ appears.", "z", brief=True)
        p = self.root / "a0.tex"
        original = p.read_bytes()
        call = subprocess.run(
            [
                sys.executable,
                "-BI",
                ROOT / "scripts/papercheck.py",
                "--root",
                self.root,
                "--tex",
                "a0.tex",
                "--english",
                "--trace-symbol",
                "z",
                "--brief",
            ],
            capture_output=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(call.returncode, 0)
        self.assertEqual(json.loads(call.stdout), r)
        self.assertEqual(p.read_bytes(), original)
        self.assertEqual(list(self.root.iterdir()), [p])
