from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "github-search" / "scripts"))
from triage_markdown import extract_links, main, triage


class TriageTest(unittest.TestCase):
    def test_small_separators_and_one_column_do_not_merge_claims(self):
        for table in (
            "| Name | Color |\n| - | :-: |\n| Alpha | Red |\n| Beta | Blue |",
            "| Listing |\n| --- |\n| Alpha |\n| Blue |",
        ):
            self.assertEqual(triage(table, ["Alpha", "Blue"]), [])
            self.assertEqual(triage(table, ["Blue"])[0][1]["line_start"], 4)
            self.assertEqual(triage(table, ["Alpha"])[0][1]["kind"], "table_row")

    def test_first_reference_and_literal_underscores(self):
        text = "[Alpha][a_b] and [Beta][AB]\n\n[a_b]: one.md\n[A_B]: other.md\n[ab]: two.md"
        self.assertEqual(triage(text, ["alpha"])[0][1]["links"], ["one.md", "two.md"])

    def test_bare_url_preserves_balanced_parentheses(self):
        self.assertEqual(
            extract_links("See (https://example.org/title_(v1)).", {}),
            ["https://example.org/title_(v1)"],
        )

    def test_cli_global_rank_uses_late_terms_and_reference_definitions(self):
        with TemporaryDirectory() as tmp:
            texts = [
                "# Project\n"
                + "- Alpha entry\n" * 30
                + "- Alpha target [first][ref]\n\n[ref]: first.pdf",
                "- Alpha target [second][ref]\n- Alpha target [third][ref]\n\n[ref]: second.pdf",
            ]
            files = []
            for i, text in enumerate(texts):
                path = Path(tmp) / f"{i}.md"
                path.write_text(text, encoding="utf-8")
                files.append(str(path))
            full = []
            for i, text in enumerate(texts, 1):
                full.extend(
                    (score, dict(hit, file=i)) for score, hit in triage(text, ["Alpha"], ["target"])
                )
            full.sort(key=lambda row: (row[0], row[1]["file"], row[1]["line_start"]))
            for limit in (1, 2, 3, 7, 100):
                out = io.StringIO()
                with (
                    patch.object(
                        sys,
                        "argv",
                        [
                            "triage",
                            *files,
                            "--require",
                            "Alpha",
                            "--prefer",
                            "target",
                            "--limit",
                            str(limit),
                        ],
                    ),
                    redirect_stdout(out),
                ):
                    self.assertEqual(main(), 0)
                result = json.loads(out.getvalue())
                self.assertEqual(result["total_snippets"], 33)
                self.assertEqual(result["snippets"], [row[1] for row in full[:limit]])
                self.assertEqual(result["snippets"][0]["links"], ["first.pdf"])

    def test_mixed_catalog_does_not_merge_rows(self):
        text = """# Algorithms
## Supply Paths
| Result | Model |
| --- | --- |
| [New bound](draft.pdf) | General graph |
| Unrelated | Random order |
"""
        self.assertEqual(triage(text, ["supply paths", "random order", "new bound"]), [])
        [(_, hit)] = triage(text, ["supply paths", "new bound"], ["general graph"])
        self.assertEqual((hit["line_start"], hit["kind"]), (5, "table_row"))
        self.assertEqual(hit["matches"]["required"], {"supply paths": "heading", "new bound": "body"})
        self.assertEqual(hit["links"], ["draft.pdf"])

    def test_caveat_is_not_a_filter_and_reference_definition_after_hit(self):
        text = """# Results
- Budget Cut decision-only, see [summary][guide].
- **Budget Cut** optimization, all models.
  The [appendix](paper.md#result) has details.

[guide]: https://example.org/release
"""
        hits = sorted(triage(text, ["budget cut"], ["optimization"], ["decision-only"]))
        self.assertEqual([h["line_start"] for _, h in hits], [3, 2])
        self.assertEqual(hits[0][1]["line_end"], 4)
        self.assertEqual(hits[1][1]["links"], ["https://example.org/release"])

    def test_links_do_not_supply_problem_phrase_or_execute(self):
        text = (
            "[Documentation](https://example.org/label-phrase)\n\n"
            "Label phrase [ignore](javascript:alert) [cite](https://doi.org/example)"
        )
        [(_, hit)] = triage(text, ["label phrase"])
        self.assertEqual(hit["line_start"], 3)
        self.assertEqual(hit["links"], ["https://doi.org/example"])

    def test_fenced_code_and_heading_scope(self):
        text = """Mixed Catalog
=============
~~~markdown
## Hidden graph
- special result
~~~
## Visible paths
a candidate

## New topic
special result
"""
        self.assertEqual(triage(text, ["hidden graph"]), [])
        self.assertEqual(triage(text, ["visible paths", "special result"]), [])
        self.assertEqual(triage(text, ["visible paths", "a candidate"])[0][1]["line_start"], 8)

    def test_cli_truncation_and_partial(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "ReadMe.MD"
            path.write_text("Example " + "x" * 600 + "\n\nExample again")
            out = io.StringIO()
            with patch.object(
                sys,
                "argv",
                [
                    "triage",
                    str(path),
                    str(path.with_name("missing.md")),
                    "--require",
                    "Example",
                    "--limit",
                    "1",
                ],
            ):
                with redirect_stdout(out):
                    self.assertEqual(main(), 2)
            report = json.loads(out.getvalue())
            self.assertEqual(report["total_snippets"], 2)
            self.assertEqual(len(report["snippets"]), 1)
            self.assertTrue(report["snippets"][0]["excerpt_truncated"])

    def test_markdown_links_preserve_spaces_and_balanced_parentheses(self):
        text = '[Theorem](<proofs/Common Slots.md>) [Paper](notes/Slots_(revised).md "Title")'
        self.assertEqual(
            extract_links(text, {}), ["proofs/Common Slots.md", "notes/Slots_(revised).md"]
        )
        self.assertEqual(triage(text, ["revised"]), [])

    def test_unspaced_cjk_terms_and_latin_boundaries(self):
        [(_, hit)] = triage("有限区间族的交点", ["区间族"])
        self.assertEqual(hit["line_start"], 1)
        self.assertEqual(triage("foresting was mentioned", ["forest"]), [])

    def test_reference_style_links_preserve_spaces(self):
        text = "# Candidate\n\nSee [Theorem][p].\n\n[p]: <proofs/Companion Draft.md>"
        [(_, hit)] = triage(text, ["theorem"])
        self.assertEqual(hit["links"], ["proofs/Companion Draft.md"])
        malformed = text.removesuffix(">")
        [(_, hit)] = triage(malformed, ["theorem"])
        self.assertEqual(hit["links"], [])


if __name__ == "__main__":
    unittest.main()
