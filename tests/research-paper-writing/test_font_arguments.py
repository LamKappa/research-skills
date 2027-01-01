"""A one-token font argument may be braced or unbraced in a manuscript."""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "skills" / "research-paper-writing"
sys.path.insert(0, str(ROOT / "scripts"))
import papercheck as pc


class FontArguments(unittest.TestCase):
    def read(self, src, *keys, terms=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "test.tex").write_text(src, encoding="utf-8")
            args = ["--root", str(root), "--tex", "test.tex"]
            for key in keys:
                args.extend(["--trace-symbol", key])
            if terms:
                (root / "map.json").write_bytes(pc.encode({"schema": "paper-map/v1", "terms": terms}))
                args.extend(["--map", "map.json"])
            return pc.run(args)

    def counts(self, src, *keys):
        rows = self.read(src, *keys)["reading"]["symbols"]
        return [rows[key]["hits"] for key in keys]

    def test_single_letter_forms(self):
        for cmd in (
            "mathrm",
            "mathbb",
            "mathcal",
            "mathbf",
            "mathsf",
            "mathtt",
            "mathfrak",
            "mathscr",
            "mathit",
            "bm",
            "boldsymbol",
        ):
            with self.subTest(cmd=cmd):
                a = "\\" + cmd
                src = "$A+" + a + "{A}+" + a + " A+" + a + " { A }$"
                self.assertEqual(self.counts(src, "A", a + "{A}"), [1, 3])

    def test_adjacent_product_and_unrelated_control_word(self):
        src = r"$\mathcal Rv + \mathcal{R}v + \mathcalRv + \mathcalR + Rv$"
        self.assertEqual(self.counts(src, r"\mathcal{R}", "R", "v", r"\mathcal{R}v"), [2, 1, 3, 2])

    def test_compound_names_and_numbers(self):
        src = r"$\mathrm{OPT}+\mathrm O PT+\mathbf1+\mathbf{1}+1$"
        self.assertEqual(
            self.counts(src, r"\mathrm{OPT}", r"\mathrm{O}", "P", "O", r"\mathbf{1}", "1"),
            [1, 1, 1, 0, 2, 1],
        )

    def test_index_and_prime_separation(self):
        src = r"$\mathbf v_i+\mathbf{v}_{i}+\mathbf v'+\mathbf{v}^2+v_i+\mathbf v$"
        self.assertEqual(
            self.counts(
                src, r"\mathbf{v}_i", r"\mathbf{v}'", r"\mathbf{v}^2", r"\mathbf{v}", "v_i", "v"
            ),
            [2, 1, 1, 1, 1, 0],
        )

    def test_locations_and_hidden_prose(self):
        src = "$\\mathsf % variable\n h$.\n$\\text{h}+\\mathsf{h}$\n% $\\mathsf h$\n\\verb|$h$|"
        rows = self.read(src, r"\mathsf{h}", "h")["reading"]["symbols"]
        self.assertEqual(rows[r"\mathsf{h}"]["sections"][0]["lines"], [1, 3])
        self.assertEqual(rows["h"]["hits"], 0)

    def test_styled_letter_is_not_a_later_bare_use(self):
        src = r"Fix $R$. Consider $\mathcal R$."
        report = self.read(src, "R", terms=[{"token": "R", "definition": "Fix $R$"}])
        self.assertEqual([a["code"] for a in report["findings"]], ["no_later_literal_use"])

    def test_literal_definitions_and_scopes_across_both_forms(self):
        src = r"\label{set}Let $\mathcal R$ vary. Take $\mathcal{R}$. \label{row}Fix $\mathcal{R}$. Use $\mathcal R$. \label{end} $\mathcal R$."
        sets = {
            "id": "sets",
            "token": r"\mathcal R",
            "definition": r"Let $\mathcal R$",
            "role": "sets",
            "unit": "family",
            "from": "set",
            "until": "row",
        }
        rows = {
            "id": "rows",
            "token": r"\mathcal{R}",
            "definition": r"Fix $\mathcal{R}$",
            "role": "rows",
            "unit": "index set",
            "from": "row",
            "until": "end",
        }
        key = r"\mathcal{R}"
        report = self.read(src, key, terms=[sets, rows])
        self.assertFalse(report["findings"])
        self.assertEqual(
            [(s["declared_ids"], s["count"]) for s in report["reading"]["symbols"][key]["sections"]],
            [(["sets"], 2), (["rows"], 2), ([], 1)],
        )
        overlap = self.read(src, key, terms=[dict(sets, until="end"), rows])
        self.assertIn("overlapping_roles", [a["code"] for a in overlap["findings"]])

    def test_retired_font_distinct_from_bare_letter(self):
        row = {
            "id": "row",
            "token": "v",
            "definition": "Let $v$",
            "role": "value",
            "unit": "cost",
            "retired": [r"\mathbf{v}"],
        }
        src = "Let $v$ vary. Choose $v$."
        self.assertFalse(self.read(src, "v", terms=[row])["findings"])
        report = self.read(src + "\n" + r"Take $\mathbf v$.", "v", terms=[row])
        self.assertEqual(
            [(a["code"], a["at"]) for a in report["findings"]], [("retired_notation", "test.tex:2")]
        )
