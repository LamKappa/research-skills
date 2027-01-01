# English mathematical prose and display punctuation

Distinguish copyediting from rewriting. For a local correction, try the smallest change that makes the sentence accurate and fluent; remove unrelated changes in vocabulary, order, line breaks or notation. If the original is already clear and correct, keep it.

## Read one full sentence across the display

Temporarily read the display as a noun phrase or assertion and identify the subject, verb, modifiers and conclusion. Display math is part of a sentence: equation numbering, indentation, alignment and page boundaries are not punctuation.

A following clause may continue the sentence:

~~~tex
The total charge is
\[
 C=\sum_{j\in J}d_j r_j,
\]
where \(d_j\) is the length of interval \(j\) and \(r_j\) is its rate.
~~~

A display can itself form the grammatical subject, so do not add a comma solely because it is displayed:

~~~tex
For a finite nonempty set \(I\), the function
\[
 f(x)=\max_{i\in I}(a_i x+b_i)
\]
is convex.
~~~

When the next sentence introduces a new argument, finish the preceding sentence with the appropriate punctuation and give the new sentence its own subject. In a multi-line formula read through the last meaningful cell. Check `\label`, `\tag`, alignment and `\nonumber` at the boundary. Put paired descriptions beside their objects if the reader would otherwise count across long lists. The [read-only check](checks.md) option `--english` flags possible periods before continuations; it is not a grammar parser.

## Who chooses what?

- "The algorithm chooses ..." is appropriate only if the needed information is visible to it. Use "There is ..." for existence and "For the analysis, fix ..." for analytic choices. "Not part of the input" is weaker than "used only in the analysis": the algorithm may compute a quantity itself. Admissibility can entail more than feasibility.
- Place a choice after the objects it may depend on, and name what is fixed or shared. "Fix a request sequence. There is a distribution that works simultaneously for all its prefixes. The coupling may depend on the prefix." Choosing the distribution before the sequence strengthens the assertion; giving a distribution for each prefix loses simultaneity. Shared need not mean unique. Honor online information constraints.
- Avoid ambiguous pronouns where two mathematical antecedents are plausible. Identify what survives a merger, deletion or relabeling. Instead of "This proves the claim," identify the inference, e.g. "Disjointness of the blocks bounds the sum by ...".
- Distinguish rates, accumulated amounts, credits, costs and bounds. An analytic credit need not be a payment by the program or positive in sign. Check the unit and direction rather than varying terminology for style. See [notation](notation.md).

## Make grammar agree with proof direction

"P only if Q" means P implies Q, "P if Q" means Q implies P, and "if and only if" requires both. State any unsupported direction rather than silently weakening a definition or result. Check whether each constant may depend on a set or parameter, or must work uniformly. Clarify stronger, larger, respectively, each, a single, unless, at least and at most. Never change a weak inequality into a strict one merely for smoother prose.

Show why non-routine actions work. Example: process request points from left to right; at the current point choose a covering interval with greatest right endpoint. If another interval covers both the current and next point, the chosen interval extends at least as far as the next point; because it also covers the current point, it covers the next. Endpoint comparison and interval continuity are separate steps. Saying only "by continuity" loses the first.

Read the revision backwards once: recover the original quantifiers, implication direction, condition, units, antecedents, and evidence boundary. Preserve explicit restrictions and the author's existing notation. Do not make unrelated rewrites.
