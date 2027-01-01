# Figures, TeX and the reading copy

For a new paper without a venue template, see the [portable layout and build instructions](paper-style.md). Start from the [editable example](../assets/manuscript.tex) or follow the same checks in your existing format.

## Identify the target version

Keep the author's language, build system and typographic conventions. For a full production pass, locate the main file, included sources, engine, fonts, macros, graphics and bibliography tools. Work on a clean authorized copy. A local suggestion rarely calls for a separate build.

For a specific venue, verify its current official template, page rules, appendix policy, anonymity, prior-version requirements and AI disclosures at the relevant date. Inspect the metadata, acknowledgments and repository links of a blind submission separately. Preserve actual credit in private. A template must not change the mathematical statement.

Check the [arXiv TeX guidance](https://info.arxiv.org/help/submit_tex.html) for an arXiv copy. For a journal, check the specific journal's instructions rather than importing a conference's page or anonymity conventions.

## Give the figure a mathematical job

Identify what the reader should be able to reconstruct. A figure can expose a boundary convention, show why a tempting exchange fails or connect a state variable to the input. Use labels consistent with the formulas and distinguish original objects, sorted positions and comparison objects. Do not rely on color alone to encode inclusion or direction.

Check the picture against one numerical example. For the [interval manuscript](../examples/intervals.tex), open and filled endpoints explain why adjacent jobs can both be selected. The predecessor column must match the drawn intervals and the recurrence. If the figure changes, check its caption and every textual reference.

## Preserve meaning through layout

Keep assumptions attached to the statements they qualify. Break long formulas at logical operators and align continuations so the scope remains visible. Give table columns explicit units and define the comparison baseline. Confirm identifiers, citation targets, equation tags and bibliography entries after moving material.

Use [read-only checks](checks.md) for a first pass. Compiling TeX can execute input. Inspect trusted source, styles, macros and build scripts first, use an authorized isolated workspace and disable shell escape. A compiler option alone does not provide complete isolation.

Build until references stabilize. Inspect the final log, actual bibliography output, page count, embedded fonts, text extraction, bookmarks and attachments. Read each rendered page at its intended size. Check headers, line endings, proof endings, equations, cross-references, figure layers and white space. Check dense diagrams at smaller sizes and in grayscale. Rebuild after a correction and update reviewer-response locators if pagination moved.

For a delivery copy, include only approved files. Check for absolute paths, hidden comments, annotations, draft layers, replacement markers and metadata that could reveal identity. State which sources were inspected, which pages were reviewed and what remains unverified. Preparing a manuscript does not authorize an external submission.

## Default A4 manuscript

When no venue format or author template has been specified, use the [A4 11pt single-column template](../assets/paper.tex), with black body text, restrained colored links (or hidelinks), a running title, a short abstract and sectional theorem/equation numbering. The older [editable teaching template](../assets/manuscript.tex) remains available. Do not automatically alter the author's existing format. For long papers use a contents list and distinguish a chapter entrance, proof start and exact final-inference location. Sample each type of long-distance cross-reference by following it to its destination and back.

Compilation can execute code in inputs. Build only trusted, authorized sources in a restricted directory with no external shell execution, and use network restrictions where available; disabling shell escape alone is not a sandbox. Read the final logs, stable citations, page count, fonts, text extraction, bookmarks and actual PDF pages at intended dimensions and grayscale. Distinguish source-only review from compiled and page-reviewed output. Check for hidden notices, local paths, private metadata, draft annotations and unintended attachments. Use [English punctuation and symbol tracing](checks.md) during source checks, then inspect actual page breaks. Changes in page locations require corresponding updates to reviewer replies.
