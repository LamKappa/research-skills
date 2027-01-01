# Read-only manuscript checks

[papercheck.py](../scripts/papercheck.py) uses the Python 3.11 standard library. It reads only explicit inputs. It runs no TeX engine, starts no subprocess, follows no input directive and writes no files. Keep the output private when it contains unpublished material, labels or file locations.

## Try the example

Run from the skill directory.

```sh
python3 -IB scripts/papercheck.py --root . \
  --tex examples/intervals.tex --map examples/intervals.json --brief
```

Expect three mapped claims, six labels and two recognized statements. Open the [TeX source](../examples/intervals.tex) and [claim map](../examples/intervals.json) to check what those counts actually cover. For example, the theorem depends on the recurrence and the prefix lemma. A missing premise inside a mathematically invalid argument can survive all structural checks.

For an authorized manuscript, set `P` to a physical directory and supply the real relative filenames. Omit absent options. List multiple TeX files in reading order.

```sh
python3 -IB scripts/papercheck.py --root "$P" \
  --tex paper.tex --tex appendix.tex --bib papers.bib \
  --aux paper.aux --log paper.log --pdf paper.pdf
```

Use normalized relative filenames such as `examples/intervals.tex`. Strip the leading `./` that some file-listing commands produce. The reader rejects links, duplicate inputs, parent traversal and certain state directories. It checks file identities during and after the read. Allow up to 64 MiB per file and 192 MiB across at most 256 files. Text inputs use UTF-8. For larger manuscripts review modules separately and inspect the cross-module dependencies.

## Compare two versions

Keep the full JSON from a first run in a new private file. Use consistently named copies of the manuscript and place the saved report under the new authorized root. A brief report omits the index required for comparison.

```sh
python3 -IB scripts/papercheck.py --root "$NEW" \
  --tex paper.tex --map claims.json --baseline previous.json
```

Inspect the exit code, `verdict`, `findings` and `changes`. Exit 0 can still mean `review`. Exit 1 indicates structural findings requiring attention. Exit 2 indicates invalid or incomplete input. The index digest records input identity, order and recognized structure. It does not authenticate a reviewer. If the report asks to rebuild an old baseline, re-read the exact original copy with the new version of the tool. Check earlier warnings separately.

## Optional claim map

Use schema `paper-map/v1`. Give each claim a stable ID. Start with the shortest important dependency chain.

| Field | Content |
| --- | --- |
| `label` | Literal TeX label of the statement or display |
| `depends` | Directly used claim IDs |
| `spec` | Nonempty named string fields for the conditions and conclusions that must survive |
| `support` | `paper`, `formal`, `citation`, `finite`, `conditional` or `open` |
| `evidence` | Specific locator or explicit gap |
| `cite` | Bibliography keys. Required for citation support |
| `lean` | Required for formal support. Supply `declaration`, `revision`, `covers`, `bridge` and `remaining` as concrete strings |

A statement without a label can receive a temporary anchor of the form `@stmt:file-number:environment:ordinal`. The numbers start at one. These anchors depend on file order and preceding environments and cannot be used with `\ref`. Prefer stable labels.

Use `agreements` to check that several labeled regions contain the same required fragments. The script normalizes consecutive whitespace. For labels outside recognized statements and displays, inspect the surrounding text yourself.

## Symbols and their scope

A basic term entry contains a `token` and a distinctive literal `definition`. When a symbol changes meaning between sections, add a stable ID, role, unit, scope and any retired spelling.

```json
{
  "schema": "paper-map/v1",
  "terms": [{
    "id": "predecessor",
    "token": "p(i)",
    "definition": "Let $p(i)$ be the largest $j<i$",
    "role": "last compatible sorted position",
    "unit": "index",
    "from": "sec:model",
    "until": "sec:recovery",
    "retired": ["q(i)"]
  }]
}
```

The range begins at the first literal label and ends just before the second, in the supplied TeX order. Omitting an endpoint extends the range to that end of the manuscript. Only mark a spelling retired when it should disappear throughout that scope. A section title before its label is outside the range.

The tool flags possible overlaps in role or unit and possible stale names. It ignores comments and common code environments, label keys, citation keys and environment names. Literal matching can miss macro expansions, adjacent products, graphics and local redefinitions. A dimensional argument still requires mathematical inspection.

## Read the changes

- `statements` and `displays` identify changed blocks. `spec_fields` separates changes to the declared contract.
- `review_claims` follows the old and new dependency graphs to affected users. `outside_blocks` points to prose, definitions and material outside recognized blocks.
- `renumbered` and `page_changes` compare what the supplied auxiliary files expose. Moved sections can invalidate reviewer responses.
- `citation_key_changes` compares key sets. `citation_use_files` checks ordered uses, optional locators and nearby labels. The meaning of a citation can change even if both lists are empty.

A proof-only edit can leave `review_claims` empty even when `outside_blocks` changes. Trace that proof back to its statement, then check the downstream uses yourself. For example, deleting the endpoint argument inside the prefix proof leaves the labeled statement intact but removes the support for the recurrence.

A source fragment can change because of spacing or comments. Conditional compilation, indirect labels, complex optional arguments and environments split across files may be missed. `\nocite` checks a key without establishing an in-text citation. A bibliography entry alone cannot establish the cited fact.

The log check recognizes common compilation, cross-reference, overflow, missing-glyph and anchor messages. The PDF check examines its envelope and digest. Establish the relation between the source, log and rendering with a separate build record. Read the final pages before making a layout judgment.

## Optional English and literal symbol review

Use `--english` to locate likely periods followed by `where`, `with`, `for each` and other lowercase continuations; `display_period_before_continuation` reports the location of the period and the following term. Read the whole sentence: the check is a prompt, not an editor. Use repeatable `--trace-symbol` for up to 16 distinct literal spellings, each at most 96 characters without spaces. `reading.symbols` reports hits, file and section, first and last usage, and (without `--brief`) deduplicated line numbers. With a valid scope map, `declared_ids` lists matching scopes. An empty list means outside the registered ranges; an absent field means there is no valid registered scope for that spelling.

~~~sh
python3 -IB scripts/papercheck.py --root . --tex examples/midpoint.tex \
  --map examples/midpoint.json --english --trace-symbol 'E(c)' --brief
~~~

The recognizer uses explicit math delimiters and ordinary math environments. It recognizes a single-letter or numeric font argument with or without braces, e.g. `\mathcal{F}` and `\mathcal F`, not the unrelated control word `\mathcalF`. Plain F does not match either styled name. A query for q does not automatically include indexed, primed or powered variants; single-character subscripts and superscripts may use braces. Indices can also be queried separately. For multi-character groups retain their literal spelling. It does not expand macros, simplify formulas, or establish semantic equality. Comments, common verbatim material, labels and ordinary prose are masked; custom delimiters, nested text, macros and complex notation can still mislead. Log the options used for a comparison. A trace alone needs no claim map and does not change the structural index.

A scope-map item may include `avoid_phrases`: up to 12 editor-confirmed literal phrases, each <=240 characters, containing that token and at least two whitespace-separated pieces. For example, if p(i) denotes the index of the last compatible job, flag the phrase `$p(i)$ is the finish time` only within its declared scope. The review finding `check_term_wording` is case-sensitive, folds consecutive whitespace, avoids joining across blank paragraphs/files/common verbatim, and reports the zero-based phrase position. The tool does not infer that a term is wrong from its unit. Retired spellings should actually be retired throughout that scope; brace variants of the same single-glyph font argument are not old terms.

## Explicit statement and proof coverage

Supply `--statement-env NAME` for a class-defined theorem-like environment (repeat as needed; at most 32 distinct explicit legal names). Use identical options for baselines, or inspect the `statement_envs_changed` warning. Labels inside recognized proofs can be bound to the claim by a `proof_labels` array, e.g. `["eq:enclosure"]` in the [midpoint map](../examples/midpoint.json). This binds an explicit source proof block to a claim; it is not theorem-proving or a claim that every unlabelled proof region is covered. Changes confined to that proof appear in `changes.proofs` and may flag dependent claims even if statement/display fingerprints are unchanged. Unmapped proof changes can appear in `outside_blocks`; an empty affected-claim list must not be treated as mathematical safety. If files are reordered or statement-environment sets change, confirm the anchors again.
