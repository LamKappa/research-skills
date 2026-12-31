# Research Skills

[中文说明](README.md) · [Download one skill](https://github.com/LamKappa/research-skills/releases/latest) · [Licensing and provenance](THIRD_PARTY.md)

Seven independent skills for research with coding agents. Each entry contains a task description, focused instructions and local examples. The working guides are primarily in Chinese. You can ask the agent to respond in your preferred language.

| Task | Skill | Try asking |
| --- | --- | --- |
| Recover prior work | [github-search](skills/github-search/SKILL.md) | Search public GitHub by definition. Which original claim actually covers this model? |
| Compare arguments | [research-route-review](skills/research-route-review/SKILL.md) | Identify the first inference that needs another assumption and give a discriminating example. |
| Keep reusable methods | [method-cards](skills/method-cards/SKILL.md) | Turn this counterexample into a Markdown card. Preview the change before saving. |
| Resume research | [research-archive](skills/research-archive/SKILL.md) | Find a failed attempt, its original evidence and any corrections. |
| Verify computations | [reproducible-computation](skills/reproducible-computation/SKILL.md) | Resume missing ranges, then check the result by a second method. |
| Try Lean tactics | [lean-beam](skills/lean-beam/SKILL.md) | Detect the project's existing Lean and Beam interfaces. Check whether the tactic works on this version. |
| Coordinate sessions | [cowork](skills/cowork/SKILL.md) | Show outstanding requests in this local Codex project without joining a session. |

## Run the offline sample

Three courses are available on Monday and Tuesday, Tuesday and Wednesday, and Monday and Wednesday respectively. Each pair can meet, yet no day works for all three. With continuous closed intervals instead, the latest starting time works. A search for a theorem about pairwise intersection must keep those cases separate.

From the checkout root, run the following on Python 3.11 or newer.

```sh
python3 -B skills/github-search/scripts/triage_markdown.py \
  skills/github-search/examples/catalog.md --require 'pairwise intersection' --prefer 'closed intervals'
```

You should get two separate rows. Compare the [interval argument](skills/github-search/examples/closed-intervals.md) with the [counterexample](skills/github-search/examples/sets.md). Neither the sample nor the offline tests require network access.

## Install a single skill

Choose a ZIP and the checksum list from [Releases](https://github.com/LamKappa/research-skills/releases), or use a checkout of the repository. For the installation helper, set `PROJECT` to an existing project directory. Preview the exact destination and file count, then replace `PLAN` with the reviewed digest. Existing skills are left intact.

```sh
python3 -B tools/skills.py check
python3 -B tools/skills.py install method-cards --project "$PROJECT"
python3 -B tools/skills.py install method-cards --project "$PROJECT" --apply PLAN
```

You can also copy the entire selected directory under `.agents/skills/`. Use `$method-cards` once your client has discovered the skill. Installing Cowork this way only copies its distribution. Project hooks and the shared database require a separate [setup](skills/cowork/references/INSTALL.md). Lean Beam uses an existing toolchain. It never selects a different Lean version to get past an error.

## Test and build

Use macOS or Linux for the full suite. Helpers use the Python standard library. Only run computational programs and wrappers you trust. Keep notes, search results, local configuration and generated records outside shared source directories.

```sh
python3 -B tools/skills.py test
python3 -B tools/skills.py build --skill method-cards --out dist
```

Choose a new output directory. Omit `--skill` to make one ZIP per skill and a checksum list. The archive format uses stable ordering, permissions and timestamps. See [LICENSE](LICENSE) for the choice of MIT or Apache-2.0 on original materials and the component-specific exceptions.
