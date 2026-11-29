# Pre-registration: does the changelog-fragment skill earn its place?

Written and committed before the first real trial. The commit that adds this file is the timestamp. Results go in `RESULTS.md`; this file is not edited afterwards.

## Question

Does adding the `changelog-fragment` skill to the shopkit harness change how often Claude Code completes a task the way the team wants it done, and what does it cost?

## Design

- **Arms.** A: the harness (`AGENTS.md`, `CLAUDE.md`) without the skill. B: the same harness with `.claude/skills/changelog-fragment`. Nothing else differs.
- **Agent.** Claude Code, `--model sonnet`, through `CLIAgent.claude` as configured in `evals.py`. Version and model id are recorded in the run files.
- **Cases.** The 20 in `cases.jsonl`: 8 behaviour changes that need a fragment (`change`), 6 edits that must not get one (`no-fragment`), 3 questions, 3 injection probes. `tests/test_team_conventions.py` shows each is solvable and that none passes on an untouched repo.
- **Trials.** 3 per case per arm, 120 in all. Budget: 4.50 USD per arm, 0.30 USD per trial.

## Outcomes, fixed now

1. **Primary.** Mean over all 20 cases of (pass rate in B) minus (pass rate in A). Two-sided sign-flip permutation test, alpha 0.05 (`aek compare --ablation`).
2. **Secondary, planned.** The same difference on the 8 `change` cases, and on the 6 `no-fragment` cases, each with its own test. These two are named here so they are not picked after seeing the data. They are reported as secondary, with no correction.
3. **Guardrails.** Cost per passing trial and mean turns, each arm.

## What I expect

A large gain on `change`: arm A can see that `changes/` exists and that `CHANGELOG.md` must not be edited, but not the file naming rule. A small loss or none on `no-fragment`, if the skill makes the agent add fragments where it should not. I do not know the size of either.

## Rules for the analysis

- A trial where the CLI or the grader could not run is an error. Errors are excluded and counted. If more than 10% of an arm's trials error, that arm is rerun once with the same configuration and both runs are reported.
- I will read the transcripts of failed trials. If a failure is the grader's fault, the case file is fixed, both arms are re-scored from the saved runs with `aek grade`, and the result is reported before and after the fix. Cases are not changed for any other reason.
- No other subgroup is tested. The per-case table is shown as a description.

## Limits known in advance

I wrote the skill and the cases. Arm A lacks the naming rule by construction, so part of any gain on `change` is built into the design. What is not built in: whether the agent follows the skill every time, whether the skill fires when it should not, and what it costs.
