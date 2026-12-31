# Audit a Lean certificate

The public standard includes [CertificateAudit.lean](../standard/CertificateAudit.lean). It defines a Lean command that inspects named imported modules, checks all their visible declarations against the public axiom ceiling and reports the dependencies of each named theorem. The default ceiling is `propext`, `Quot.sound` and `Classical.choice`. A project can require fewer assumptions for individual roots.

## Declare the intended scope independently

Before generating a candidate, prepare a [scope file](../examples/packing/scope.json) with `schema` equal to `certificate-scope/v1`. List the owned module names in `modules` and the fully qualified theorem names in `roots`. Both arrays must be nonempty and contain no duplicates. Use the order you intend to pass to the Lean command.

For a theorem that must remain axiom-free, add an entry such as `"axiom_limits": {"MyProject.exactBound": []}`. A list of names allows just that subset of the public ceiling. Unlisted roots retain the public ceiling. Preserve the scope separately from the candidate and have a reviewer check its completeness.

## Run the Lean command

Use the exact audit source referenced by the binding. Compile it as `CertificateAudit` through the project's approved build process. Keep a separate review file that imports the audit module and the candidate's public entry point. The [example review](../examples/packing/Review.lean) uses the following pattern.

```lean
import CertificateAudit
import Consumer

#print axioms Shipping.rows_sound
#print axioms Shipping.sound
#print axioms Shipping.accepted
#print axioms Shipping.certified
#print axioms shipment_plan

#certificate_audit modules [Task, Checker, Instance, Consumer]
  roots [Shipping.rows_sound, Shipping.sound, Shipping.accepted, Shipping.certified, shipment_plan]
```

Use the actual module and declaration names in your project. The audit checks imported declarations, including helpers that are absent from the root proof. It rejects an unknown or empty module, a duplicate name, a root outside the listed modules, a non-theorem root or an unapproved axiom. The module list is explicit. Inspect any hidden declarations or separate facets outside the imported view. Never rely on this command to discover what the project should have included.

Record the unmodified plain output and actual exit code. On success there is one line beginning `CERTIFICATE_AUDIT` followed by JSON. A nonzero exit or missing result is a failed review. The runtime and source of a received report must be checked before using it. Untrusted Lean files require an appropriate isolated environment.

## Check the recorded report

From a batch directory containing all four inputs, run the [report checker](../scripts/check_audit.py). Set `CHECK_AUDIT` to its absolute path, `RC` to the saved exit code of Lean, and `VERSION_TEXT` to the banner from the actual compiler. Capture `RC=$?` immediately after the Lean invocation, before any other command.

```sh
python3 -IB "$CHECK_AUDIT" --record rules.json --scope scope.json \
  --log Review.log --exit-code "$RC" --lean-version "$VERSION_TEXT"
```

This command checks the public policy receipt, compiler revision, ordered modules, nonempty declaration counts, root names and per-root dependencies. It returns `report_consistent` with a summary digest. It cannot authenticate a log, execute Lean, establish that the reviewed source produced the log or inspect the meaning of a theorem.

For a trust-preserving change, add `--baseline previous-audit.json` using a trusted earlier JSON summary from this checker. Both the complete scope bytes and the policy binding must be identical. Each new axiom set must be a subset of its counterpart. A new compiler or changed scope requires a separate comparison with its differences stated explicitly.

## Final review

Compare the source manifest to the actual build, verify the semantic statement independently and exercise a downstream import. Use the [evidence checklist](evidence.md) to distinguish a successful computation from a verified application, complete coverage, a kernel replay and an independent review.
