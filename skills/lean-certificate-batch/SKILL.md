---
name: lean-certificate-batch
description: "Use the bundled Lean computation certificate standard or a project's approved rules to plan, check and replay finite enumeration, reflection and numerical proofs. Audit coverage, proof dependencies and performance claims. Skip ordinary deductive proofs and calculations outside Lean."
license: MIT OR Apache-2.0
---
# Lean certificate batches

[Read the complete public standard](standard/CertificateRules.v1.0.md) · [Try a real Lean example](examples/packing/walkthrough.md) · [Batch record template](assets/batch-record.md)

A certificate is a proposed witness. Before optimizing its check, identify the original theorem, its exact inputs and the complete set of obligations. Keep the proof of checker soundness, the check of the proposed data and the implication back to the original goal separate.

## Select the rules

**New project without a policy.** Read the [bundled standard v1.0](standard/CertificateRules.v1.0.md) and inspect the [audit command](standard/CertificateAudit.lean). To print the full text without a compiler or project, run this from the skill directory.

```sh
python3 -IB scripts/batch.py standard
```

When authorized to adopt the standard, follow [project setup](references/adoption.md). In an existing project with an approved policy, use the [project's rules directory](references/rules.md) or its explicitly selected [trusted reader](references/reader.md). A missing or damaged historical binding must never cause a switch to the bundled policy.

**Existing batch.** Recover its recorded policy. Shards, retries and resumed work within a batch share that original binding. Do not change an active project, restart paused work or update a frozen receipt.

## Start or replay

Set `BATCH` to the absolute path of [scripts/batch.py](scripts/batch.py) and `RULES` to the adopted directory. Work in an authorized batch directory.

```sh
python3 -IB "$BATCH" start --rules-dir "$RULES" --record rules.json
```

Read the entire returned document. If the display is truncated, retrieve the exact version using the receipt and verify its full digest. Record the version and SHA-256 before generating evidence. When the project has its own record system, omit `--record` and keep the binding there. Request a receipt in the first read if needed. Another `start` could see a newer active policy.

For each **new** batch, read the current policy again. To continue this same batch, use the original receipt.

```sh
python3 -IB "$BATCH" replay --rules-dir "$RULES" --record rules.json
```

Replay checks the document, version, digest, recorded toolchain, audit digest and axiom list. Supply `--lean-version` with the compiler banner when you also want to check the selected compiler against the receipt. If only a version and hash survive, `replay --at VERSION --expect SHA256` checks the original text but cannot recover the earlier trust settings.

## Produce and check the evidence

Follow the bound document. Use the [evidence checklist](references/evidence.md) and the [record template](assets/batch-record.md) when preparing a handoff. For the public standard, [run a module and theorem audit](references/audit.md) against an independent list of required roots. Report the exact scope and anything still open. A receipt records a policy. Only the mathematical argument and the required verification can establish the theorem.

For a complete example, [the packing walkthrough](examples/packing/walkthrough.md) starts from an independent specification, proves a checker sound for every list, verifies an optimal allocation for one input, imports it from another module and inspects the actual transitive axioms. The separate [toy rule versions](examples/rules/index.json) exercise version changes only.
