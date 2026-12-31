# Adopt the public standard in a Lean project

The skill directory contains a complete, versioned [standard](../standard/CertificateRules.v1.0.md), a [Lean audit module](../standard/CertificateAudit.lean) and a [manifest](../standard/manifest.json) recording their exact bytes and axiom ceiling. Read the standard before deciding whether it fits the project. Its public version number is independent of the package release number.

Use Python 3.11 or later on macOS or Linux. The policy reader uses only the standard library. Reading the standard does not need Lean. A real proof and the optional example require an installed Lean 4 toolchain.

## 1. Inspect the package

From the installed skill directory, save the path in a shell variable for the following commands.

```sh
BATCH="$PWD/scripts/batch.py"
python3 -IB "$BATCH" standard
python3 -IB "$BATCH" standard --json
```

The first command prints the full Markdown verbatim. The second returns `profile` and `body`. Both check the document and audit digests. Neither creates a batch receipt or chooses a compiler.

## 2. Initialize a fresh policy directory once

Skip this step if your project already has approved rules. Set `PROJECT` to the project root. Use the compiler the project already selected. Do not change a pin to fit the example. When `lean` selects the trusted, installed project compiler, the following commands locate its SDK. If the SDK is outside your search path, set `LEAN` directly to its `bin/lean` and skip the two lines that locate it.

```sh
cd "$PROJECT" || exit 1
SDK="$(lean --print-prefix)" || exit 1
LEAN="$SDK/bin/lean"
VERSION_TEXT="$("$LEAN" --version)" || exit 1
python3 -IB "$BATCH" init --lean-version "$VERSION_TEXT"
```

The helper reads `lean-toolchain` in the current directory. For a project with a different lock mechanism and no such file, supply the actual pinned release selector explicitly with `--selector`. It cannot override a different selector in the local file. The numeric version must agree with the banner, which must contain a full compiler commit. A custom or nightly selector without a compatible release banner needs the [manual directory procedure](rules.md).

`init` creates a new `certificate-rules/` containing the policy, the audit source and `index.json`. Use `--rules-dir NAME` for a different new directory under the current workspace. It refuses an existing destination and never rewrites old policies. The index is written last. If creation is interrupted, inspect the partial directory and retain any unrelated work.

The helper records **supplied** compiler information. It cannot prove that an executable was trusted or that a later build used it. Check the toolchain, dependency lock and actual build command independently. Review the proposed policy files under the project's own approval process.

## 3. Bind the new batch

After adoption, set `RULES` to the physical policy directory and `WORK` to the authorized workspace for this batch. A receipt belongs to one batch. Keep it separate from the policy.

```sh
RULES="$PROJECT/certificate-rules"
cd "$WORK" || exit 1
python3 -IB "$BATCH" start --rules-dir "$RULES" \
  --lean-version "$VERSION_TEXT" --record rules.json
```

Read the returned rules before choosing the certificate representation. Keep the original input manifest and named target list alongside the [batch record](../assets/batch-record.md). Recompute the compiler banner from the actual executable before a future replay.

```sh
VERSION_TEXT="$("$LEAN" --version)" || exit 1
python3 -IB "$BATCH" replay --rules-dir "$RULES" \
  --lean-version "$VERSION_TEXT" --record rules.json
```

## 4. Build and audit

Compile the project under its own dependency and resource controls. Run the [audit procedure](audit.md) in a separate importing file and compare the result against the predeclared roots. Do not assume a clean audit proves that the statement matches the problem.

## Change the policy deliberately

Keep the document, audit source and index entry of every retained version. If you edit the rules, allowed axioms, compiler binding or audit code, select a new version and create a new entry with `describe`. A stricter project can impose per-root axiom ceilings in its scope file. A different project-wide ceiling needs a corresponding audit implementation and a revised policy. The packaged consistency checker is for the unmodified public profile. Preserve the old authority for frozen work.
