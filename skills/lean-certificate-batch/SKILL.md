---
name: lean-certificate-batch
description: "Start or replay a versioned rules binding for a Lean computation certificate. Use before a new finite enumeration, reflection check, numerical bound or batch verification, and when auditing a frozen run. Ordinary deductive proofs and calculations outside Lean do not need this workflow."
license: MIT OR Apache-2.0
---
# Lean certificate batches

Bind each new batch to the project's complete current rules before choosing a reduction, generating a certificate or checking it. For work already underway, recover the original binding. An existing batch keeps the same rules across shards, retries and resumed work.

The [reader](scripts/batch.py) runs with Python 3.11 or later on macOS and Linux. It verifies a policy and its recorded metadata. It never starts Lean, launches a job, approves a proof or changes the active version.

## Start a batch

Identify the batch, project authority and allowed workspace. Use the project's trusted rules directory or its explicitly chosen reader. When using a directory, set `BATCH` to the absolute path of this skill's `scripts/batch.py` and `RULES` to that directory. Run from the batch workspace.

```sh
python3 -IB "$BATCH" start --rules-dir "$RULES" --record rules.json
```

Read the **entire** returned document. Preserve the version and full-document SHA-256 in the batch record. If the display was truncated, use the recorded version to recover the exact text and check the digest. When the project already records the binding, omit `--record` and use its record system. If a file is needed, create it during the first read. A second `start` could observe a newer policy.

Each new batch reads the active rules again, even in the same conversation. If the policy, digest or authority cannot be established, pause dependent work and report the precise discrepancy. Do not substitute a remembered version, the example policy or the latest policy for a missing historical version.

## Apply the rules

Identify the original inputs, target, quantifiers and complete set of obligations before reducing them. Follow the project's own toolchain, resource constraints and review procedure. Keep distinct evidence for checker soundness, coverage of the required cases and the implication back to the theorem. See [the evidence checklist](references/evidence.md).

## Replay an existing batch

```sh
python3 -IB "$BATCH" replay --rules-dir "$RULES" --record rules.json
```

This checks the version, exact rules, document name, toolchain selector, recorded Lean revision, audit digest and permitted axioms. A mismatch needs investigation. A replay never replaces the receipt or advances to another version.

If only the original version and document hash survive, use `replay --at VERSION --expect SHA256` with the same policy source. This identifies the original text but cannot establish that the earlier toolchain, audit code or axiom list was the same.

## Try it offline

Run from the skill directory. Both commands read synthetic data only.

```sh
python3 -IB scripts/batch.py start --rules-dir examples/rules
python3 -IB scripts/batch.py replay --rules-dir examples/rules --at v1 \
  --expect 430a889735dfd6d5bd90f759f554133ff531f3cc3e70a6b3676f05366f1b6092
```

The second command uses the full digest from the v1 entry in the [example index](examples/rules/index.json). The first command reads v2 and the second reads v1. No compiler or project checkout is needed for this exercise.

[Set up a rules directory](references/rules.md) · [Connect a trusted executable](references/reader.md)
