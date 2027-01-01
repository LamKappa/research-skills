# What has this paper established?

## Compare three versions of the claim

Write one sentence for the closest comparable result in the field, another for the authors' prior result and a third for the current manuscript. For each, identify the output, benchmark, algorithm and proof boundary. Look for the precise difference. A method may have been introduced earlier, proved for one family later and extended to a larger class here. Avoid priority or record claims when the search does not support them.

A numerical ratio can stay constant while its benchmark improves. Suppose an earlier paper proved a ratio of $r$ against the integral optimum. The new paper proves the same guarantee against a cost-dependent relaxation using the same output. A defensible opening might read as follows.

> We prove that the same algorithm retains its ratio when the integral optimum is replaced by the value of a polynomial-size relaxation whose constraints depend on the input costs.

Make the antecedent of “same” explicit. If the construction has changed, identify the actual program. Explain early how the relaxation is built from available information, especially when a reader might suspect it uses the final answer.

## Read the abstract alone

A neighboring researcher should be able to answer four questions.

1. What is the input, and what must a solution do? Name a concrete application, comparable bound or structural obstacle to explain the stakes.
2. What does the paper guarantee, under which model and against which benchmark? Preserve the qualifiers that change the answer. For each proposed deletion, try an input admitted by the shorter wording but excluded by the theorem.
3. What was hard about the previous approach? If the record only shows where one analysis stops, describe that limitation without inventing a broader history of failed methods.
4. What operation or argument makes the improvement possible? Explain one decision the program can actually make or one relation the analysis establishes. Move internal parameter names and proof bookkeeping into the technical overview.

Examples of important qualifiers include empty solutions, repeated objects, fixed parameters, the adversary's information, infeasibility handling and whether a witness is recovered. An exact theorem can carry encoding detail omitted from a conventional short name. Restore any omitted condition that makes the abstract promise more than the theorem.

Expand pronouns when compressing a claim. In “one budget works for every plan, and each plan may choose a different route,” the budget stays fixed. “Each may choose its own” loses the object of choice. Similarly, successive sentences about two consequences of a lemma do not establish a logical implication between them.

## Shape the introduction around the obstacle

Choose a few comparable sources when authorized. Identify where each introduces the task, benchmark, main theorem, obstacle and new idea. Pick an order that helps this paper's reader. A long argument may benefit from a separate technical overview. Follow the venue's current rules for page counts and appendices.

A small example earns space when it exposes a failed inference and illustrates the repair. Give the threshold and both sides of the comparison, identify the weakest claim it refutes and return to the example at the point of proof. A worked instance cannot replace coverage of all inputs.

In related work, separate historical comparison from a result used as a premise. Name the authors when adjacent sentences switch sources. At an actual invocation give the exact version, locator and required form. See [checking algorithms and references](algorithms.md).

## Compare the opening with the theorem

Put the strongest joint guarantee in one citable statement if it holds for the same output under the same hypotheses. Derive weaker corollaries explicitly. For positive $r$, the facts $L_0 \le L$ and $c \le rL$ alone leave $c \le rL_0$ unproved.

For long manuscripts, consider a compact navigation table giving a claim, its entry point and the actual argument or appendix location. Check every link against the final rendering. Test both the opening and the proof with the [reader protocol](readers.md).

## Keep the opening specific to its genre

A structural theorem can foreground the decomposition; a negative result can explain the class of instances that defeats the proposed property; a short proof can explain the hypothesis removed. An exposition should state which results are compared and why, not claim exhaustive literature coverage without evidence. Do not present a checklist of verification steps as the mathematical advance. When a sentence changes author or comparison object, repeat the concrete subject. Before rejecting a restriction, try an input newly admitted by the shortened sentence. Distinguish prior work that gives a historical benchmark from a theorem the proof actually calls.

For a long manuscript, a small navigation table can link each important inference to the point that establishes it, not just the chapter opening. Maintain the map to the actual compiled pages. A cost bound relative to a new lower bound L is not automatically the same bound relative to a smaller lower bound.
