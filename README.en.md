# From a search result to a reusable argument

[Research Skills](README.md) · [中文说明](README.zh-CN.md)

This walkthrough uses the meeting-time example from the homepage. Run each command at the repository root. The first three steps only read the bundled examples. The final step creates a temporary notebook if you choose to save your work.

## 1. Separate two similar claims

```sh
python3 -B skills/github-search/scripts/triage_markdown.py \
  skills/github-search/examples/catalog.md --require 'pairwise intersection' --prefer 'closed intervals'
```

The results point to two different table rows. The [endpoint argument](skills/github-search/examples/closed-intervals.md) assumes intervals. The [three-day example](skills/github-search/examples/sets.md) allows arbitrary sets. Combining the conclusion of one row with the assumptions of the other would produce a false claim.

## 2. Check the attempted proof

```sh
python3 -B skills/research-route-review/scripts/check_route.py \
  --project-root skills/research-route-review/examples --plan 'handoff.md#sets'
python3 -B skills/research-route-review/scripts/check_route.py \
  --project-root skills/research-route-review/examples --plan 'handoff.md#intervals'
```

The first report recommends dropping the pairwise rule for general sets. The second points to the construction for a restricted class. Open the [evidence](skills/research-route-review/examples/evidence.md) and check the inference. A structurally valid checkpoint can still contain a mathematical mistake.

## 3. Find the method without knowing its name

```sh
python3 -B skills/method-cards/scripts/cards.py --demo --term 'common time'
python3 -B skills/method-cards/scripts/cards.py --demo --card common-time.md
```

Try another phrase, such as `latest start`. A useful card should say when the method applies, how to use it and which example would rule out a broader claim. To keep your own cards, start with the [save and revision guide](skills/method-cards/references/save.md).

## 4. Save just the evidence you need

```sh
WORK="$(mktemp -d "${TMPDIR:-/tmp}/notebook.XXXXXXXX")" || exit 1
printf '%s\n' "$WORK"
ARCHIVE=skills/research-archive/scripts/archive.py
DRAFT=skills/research-archive/examples/sets.json
python3 -B "$ARCHIVE" --db "$WORK/notes.sqlite" init
python3 -B "$ARCHIVE" --db "$WORK/notes.sqlite" add "$DRAFT"
```

The preview includes the evidence name and its digest. Review the scope and replace `PLAN` with the returned plan digest. The same preview cannot authorize changed evidence.

```sh
python3 -B "$ARCHIVE" --db "$WORK/notes.sqlite" add "$DRAFT" --apply PLAN
python3 -B "$ARCHIVE" --db "$WORK/notes.sqlite" resume --topic meetings
python3 -B "$ARCHIVE" --db "$WORK/notes.sqlite" restore meeting-01 --out "$WORK/restored"
```

Compare `days.txt` in the restored folder with the [original evidence](skills/research-archive/examples/days.txt). To keep an argument and its relative links usable later, include all referenced files in the record. The [archive guide](skills/research-archive/references/records.md) explains corrections, reviews and exchanging a single entry.

## 5. State only what the evidence supports

Try this request with [Research Paper Writing](skills/research-paper-writing/SKILL.md).

> Rewrite “every pair has a witness, so a witness exists for the whole family.” State why this fails for arbitrary sets and supply the missing assumption under which the latest start works.

A precise revision can be short. For arbitrary sets the common time can depend on the pair. For a finite nonempty family of pairwise intersecting nonempty closed bounded intervals, choose the largest left endpoint. Each interval starts at or before that point and intersects an interval starting there, so it ends at or after that point. Closedness gives the shared witness.

The [editable manuscript](skills/research-paper-writing/assets/manuscript.tex) turns this example into a short paper. Its [writing standard](skills/research-paper-writing/references/writing-standard.md) explains how to keep the construction, the guarantee and the counterexample aligned. To see why the reading scope matters, compare the supplied [A](skills/research-paper-writing/examples/pair/A.md) and [B](skills/research-paper-writing/examples/pair/B.md) excerpts using the two illustrative ballots.

```sh
python3 -IB skills/research-paper-writing/scripts/panel.py \
  --root skills/research-paper-writing/examples/pair --rubric rubric.json \
  --paper A=A.md --paper B=B.md --vote r1.json --vote r2.json
```

B scores 91.67 and A scores 22.92 in the exercise. Both ballots record the counterexample to A. B changes the domain. A high score for B leaves the unrestricted claim refuted. For an actual paper, see the [27 criteria](skills/research-paper-writing/references/rubric.md) and [review instructions](skills/research-paper-writing/references/panel.md).

## 6. From a policy to a checked certificate

Read the [full certificate standard](skills/lean-certificate-batch/standard/CertificateRules.v1.0.md) in your browser or print it locally. This step needs only Python.

```sh
python3 -IB skills/lean-certificate-batch/scripts/batch.py standard
```

The [packing example](skills/lean-certificate-batch/examples/packing/walkthrough.md) proves why a list of box counts is valid and optimal, then checks a concrete proposal. Set `LEAN` to the actual installed SDK's `bin/lean`. The following command works in a fresh output directory and leaves your project alone.

```sh
DEMO="$(mktemp -d "${TMPDIR:-/tmp}/packing.XXXXXXXX")" || exit 1
printf '%s\n' "$DEMO"
python3 -IB skills/lean-certificate-batch/scripts/run_example.py \
  --lean "$LEAN" --out "$DEMO/packing"
```

The output records three separate facts. The receipt identifies the policy. The Lean proof derives the result from the checker. The audit reports which assumptions each theorem used. Review the [source of the theorem](skills/lean-certificate-batch/examples/packing/Task.lean) independently to see whether it answers the intended question.

To use the policy in a new project, follow [project setup](skills/lean-certificate-batch/references/adoption.md). A writing-only request can cite an existing receipt without starting a new proof batch.

## Proof-centered manuscripts and local review

The writing skill now includes a [15-item proof rubric](skills/research-paper-writing/assets/panel-math.json), [proof obligations](skills/research-paper-writing/references/mathematics.md), [English mathematical prose](skills/research-paper-writing/references/english.md), [numerical and experimental evidence](skills/research-paper-writing/references/experiments.md) and a [midpoint teaching note](skills/research-paper-writing/examples/midpoint.tex). Use `--math-standard` for proof manuscripts; `--standard` preserves the 27-item algorithm rubric. The read-only checker can trace literal symbols and statement-specific proofs and flag possible English display continuations. It cannot certify mathematical correctness.
