# Research Skills

**Eight independent Codex skills for mathematical research.** Find prior work, test an argument, preserve the evidence and write a paper that makes the result easy to check.

[Download a skill](https://github.com/LamKappa/research-skills/releases/latest) · [Worked example](README.en.md) · [Installation](#install-one-skill) · [中文说明](README.zh-CN.md)

| What you need | Skill | What to expect |
| --- | --- | --- |
| Find prior work | [github-search](skills/github-search/SKILL.md) | A claim traced to a specific commit, with assumptions checked against your question |
| Review a proof strategy | [research-route-review](skills/research-route-review/SKILL.md) | The first unsupported step and a test that could rule it out |
| Reuse a technique | [method-cards](skills/method-cards/SKILL.md) | Searchable Markdown cards with hypotheses, examples and limits. Preview edits before saving |
| Resume a line of research | [research-archive](skills/research-archive/SKILL.md) | A local record of attempts, counterexamples, corrections and the evidence behind them |
| Reproduce a calculation | [reproducible-computation](skills/reproducible-computation/SKILL.md) | Resumable blocks, coverage checks and an optional independent calculation |
| Start or replay a Lean certificate batch | [lean-certificate-batch](skills/lean-certificate-batch/SKILL.md) | A complete [certificate standard](skills/lean-certificate-batch/standard/CertificateRules.v1.0.md), a Lean axiom audit and a worked proof |
| Write a mathematical paper | [research-paper-writing](skills/research-paper-writing/SKILL.md) | A [writing standard](skills/research-paper-writing/references/writing-standard.md), an editable TeX paper and [27 criteria](skills/research-paper-writing/references/rubric.md) for single or paired reviews |
| Coordinate Codex sessions | [cowork](skills/cowork/SKILL.md) | Local requests, replies and corrections that preserve each session's own goal |

## Try it offline

Suppose three groups want to meet. Each pair can meet on some day. Does one day work for all three?

| Group | Monday | Tuesday | Wednesday |
| --- | :---: | :---: | :---: |
| A | ✓ | ✓ | |
| B | | ✓ | ✓ |
| C | ✓ | | ✓ |

No column has three check marks. A proof that picks a day for each pair has quietly changed what it needs to show. If every group's availability is a single closed interval, however, the latest starting time works. Group C is the one that breaks this assumption.

Try the example with Python 3.11 or later from the checkout root. No network access or installation is needed.

```sh
python3 -B skills/method-cards/scripts/cards.py --demo --term 'common time'
python3 -B skills/research-route-review/scripts/check_route.py \
  --project-root skills/research-route-review/examples --plan 'handoff.md#sets'
```

The first command finds a [counterexample](skills/method-cards/examples/cards/pairwise.md) and a [construction](skills/method-cards/examples/cards/common-time.md). The second shows why the general rule fails. Change `#sets` to `#intervals` to see exactly what the extra assumption buys you. The [walkthrough](README.en.md) shows how to save and retrieve the evidence.

### Two more offline examples

Read the complete [public certificate standard](skills/lean-certificate-batch/standard/CertificateRules.v1.0.md) or check the [weighted scheduling manuscript](skills/research-paper-writing/examples/intervals.tex) and its claim map. These examples run without a Lean installation or TeX engine.

```sh
python3 -IB skills/lean-certificate-batch/scripts/batch.py standard
python3 -IB skills/research-paper-writing/scripts/papercheck.py \
  --root skills/research-paper-writing --tex examples/intervals.tex \
  --map examples/intervals.json --brief
```

The first prints the full standard. The second reports three claims and six labels. To check an actual certificate, run the [packing example](skills/lean-certificate-batch/examples/packing/walkthrough.md) with an installed Lean 4 SDK. The example proves feasibility and optimality, imports the result and checks its axiom dependencies.

### Score one reading or compare two excerpts

Use the [writing guide](skills/research-paper-writing/references/writing-standard.md) and [editable A4 TeX template](skills/research-paper-writing/assets/paper.tex) for a new paper. To see how evidence, omissions and objections affect a score, recompute the [worked review](skills/research-paper-writing/examples/intervals-review.json) from the repository root.

```sh
python3 -IB skills/research-paper-writing/scripts/panel.py --single --standard \
  --root skills/research-paper-writing/examples --paper A=intervals.tex --vote intervals-review.json
```

Expect 92.78 on 90 points of available weight, with one question unresolved. This is a calculation from supplied judgments. The [review guide](skills/research-paper-writing/references/panel.md) shows how to issue a blank form for your own paper and run a paired comparison with two short excerpts.

## Install one skill

Each skill can run on its own. Inside a single extracted folder use the commands in its `SKILL.md`. The `skills/…` paths on this page start at the full checkout root.

Download the ZIP you want and `SHA256SUMS` from [Releases](https://github.com/LamKappa/research-skills/releases). Verify the checksum and put the extracted skill folder under `.agents/skills/` in a project that [supports skills](https://developers.openai.com/codex/skills/). Keep the entire folder together.

Alternatively, use the installation helper. Set `PROJECT` to an existing project directory.

```sh
git clone https://github.com/LamKappa/research-skills.git
cd research-skills
python3 -B tools/skills.py list
python3 -B tools/skills.py install method-cards --project "$PROJECT"
```

The preview shows the destination, file count and plan digest. Review it and replace `PLAN` below with that digest. The helper refuses to overwrite an existing skill.

```sh
python3 -B tools/skills.py install method-cards --project "$PROJECT" --apply PLAN
```

Once the client discovers the skill, try asking it to `Use $method-cards to turn this counterexample into a reusable card. Show the draft first.` You can write your own notes and ask questions in any language.

## Requirements and scope

The Python helpers use the standard library. Use macOS or Linux for the full test suite and file locking. Each skill documents its own inputs and side effects.

- **GitHub search** uses public endpoints for online queries. Its [sample catalog](skills/github-search/examples/catalog.md) works offline.
- **Research notes and computations** use folders and files you select. Only run programs you trust. Keep working data outside shared source directories.
- **Lean certificate batches** can [adopt the bundled policy](skills/lean-certificate-batch/references/adoption.md) or use an existing project-approved rules directory or reader. A frozen batch retains its original binding.
- **Paper writing** can work directly with a draft. The [source checks](skills/research-paper-writing/references/checks.md) and [reviews](skills/research-paper-writing/references/panel.md) use Python alone. Only the [typesetting example](skills/research-paper-writing/references/paper-style.md) needs a TeX installation.
- **Cowork** has a [disposable demo](skills/cowork/scripts/demo.py). An `unverified_degraded` client status is expected during the demo. Copying the skill leaves project hooks and the coordination database untouched. [Project setup](skills/cowork/references/INSTALL.md) is a separate step.

## Test and package

```sh
python3 -B tools/skills.py check
python3 -B tools/skills.py test
python3 -B tools/skills.py build --out dist
```

The checks cover the [catalog](catalog.json), file digests, local links and offline tests. The build produces one ZIP per skill and a checksum file. Choose a fresh output directory. Repeat `--skill NAME` to build a subset. Fixed ordering, timestamps and file permissions make the same source reproducible across builds.

## License

Choose [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE) for original material. Cowork and its tests retain MIT. See [credits and changes](THIRD_PARTY.md).

## Proof-centered manuscripts and local review

The writing skill now includes a [15-item proof rubric](skills/research-paper-writing/assets/panel-math.json), [proof obligations](skills/research-paper-writing/references/mathematics.md), [English mathematical prose](skills/research-paper-writing/references/english.md), [numerical and experimental evidence](skills/research-paper-writing/references/experiments.md) and a [midpoint teaching note](skills/research-paper-writing/examples/midpoint.tex). Use `--math-standard` for proof manuscripts; `--standard` preserves the 27-item algorithm rubric. The read-only checker can trace literal symbols and statement-specific proofs and flag possible English display continuations. It cannot certify mathematical correctness.
