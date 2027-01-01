# A portable paper layout

Use the author's required format or the destination's current instructions when available. For a free-standing English manuscript, the [editable template](../assets/manuscript.tex) gives one complete option. It contains a theorem, a worked table, a vector diagram, a failure case and an evidence statement. All of those elements are in one source file. Its example concerns meeting times and makes no research priority claim.

## Build a copy

Reading or scoring the manuscript does not require TeX. To typeset this example, use pdfLaTeX with `article`, `geometry`, `amsmath`, `amsthm`, `booktabs`, `fancyhdr` and `hyperref`. The file uses Latin Modern, `microtype` and `caption` when installed. The separate [interval scheduling example](../examples/intervals.tex) also uses `fontenc`, `newpxtext`, `newpxmath`, `microtype`, `xcolor` and TikZ. Those additional dependencies are unnecessary for the starter file.

Inspect the source before compiling it. From the skill directory set `WORK` to a **new** directory path under an existing workspace you control. The subshell stops if the destination exists or a command fails.

```sh
(
  set -eu
  : "${WORK:?Set WORK to a new directory path}"
  mkdir "$WORK"
  cp assets/manuscript.tex "$WORK/paper.tex"
  cd "$WORK"
  pdflatex -no-shell-escape -halt-on-error -interaction=nonstopmode paper.tex
  pdflatex -no-shell-escape -halt-on-error -interaction=nonstopmode paper.tex
)
```

Check the final log and repeat if references are still changing. The example uses no external figures, bibliography database, local style file, shell command or downloaded font. A new directory is useful for reproducibility. It does not isolate untrusted TeX. Use your normal restricted build environment for someone else's source.

After a successful build, return to the skill directory. Check the visible structure of the output with the following optional command. Supply the physical directory path to the reader.

```sh
python3 -IB scripts/papercheck.py --root "$(cd "$WORK" && pwd -P)" \
  --tex paper.tex --aux paper.aux --log paper.log --pdf paper.pdf --brief
```

Open the actual pages. The first page should show the problem, theorem and proof. The second shows the same input in the table and diagram. The three filled intervals meet at hour 5, and moving the last start to 6 creates a disjoint pair. Pagination can change with font availability. Check again after editing.

## Adapt the example

| Part | Starting point | Check after editing |
| --- | --- | --- |
| Page | A4, 11 pt, 157 × 238 mm text area, 29 mm top margin, line spread 1.025 | Preserve readable line length and enough space for equations. Remove the teaching page break before reflowing a new paper |
| First page | Plain page style, centered title, byline, version and abstract | Replace all teaching text and metadata. Use truthful authorship, version, date and disclosures. Follow the venue's anonymity rules |
| Interior | Short italic title, small-cap section mark, thin rule and centered page number | Shorten running marks that collide. Check unnumbered sections, references and appendices |
| Statements | Shared theorem and lemma numbering, separate proofs, stable labels | Keep conditions next to their claims. Break displays at logical relations and keep punctuation and proof endings visible |
| Tables and figures | Units, row identities, a minimum of rules, vector marks and a caption explaining the conclusion | Recompute one row. Confirm direction, endpoints, scale and meaning without relying on color |
| End matter | Evidence scope and actual contribution history | Cite the specific version and locator at each use. Include complete bibliography entries and stable links where available. Use only rights and review claims that apply to this copy |

Produce a separate venue copy if its requirements differ. Inspect the final PDF at reading size, including bookmarks, text extraction, fonts, references and any attachments. Inspect the source for comments and identifying metadata before sharing it. The [production guide](production.md) separates source checks, rendering and final review.

## A4 single-column default for a fresh paper

The [generic template](../assets/paper.tex) provides an 11pt article, 25 mm margins, black body material, sectional theorem/equation numbering, a running title, and hyperref with restrained links. The [midpoint example](../examples/midpoint.tex) and [A4 interval scheduling](../examples/intervals-a4.tex) are teaching papers. A venue class or existing author template takes precedence. Keep standard mathematical notation rather than inventing novel typographic conventions. If pure black is required, use hidelinks. For a long paper enable the contents when helpful, locate actual proof endings, and check labels in the rendered PDF.
