# Results: does the changelog-fragment skill earn its place?

Run on 2026-11-29 with Claude Code 2.1.316 (`claude-sonnet-5-5`), at commit `d26ef65`, which is the commit that added `PREREGISTRATION.md`. 120 trials, 0 errors, 3.76 USD. The runs are in `runs/`, and `tests/test_team_conventions.py` checks that they still give the numbers below.

```bash
aek compare examples/team_conventions/runs/without.json examples/team_conventions/runs/with.json --ablation
```

## Primary outcome

| | Without the skill | With the skill |
|:---|---:|---:|
| Pass rate, 20 cases x 3 trials | 60.0% | 96.7% |
| Passes all 3 trials (pass^3) | 60.0% | 95.0% |

The pass rate moved **+36.7 points** (95% CI +16.7 to +56.7), sign-flip permutation p = 0.008. At the pre-registered alpha of 0.05 the skill improves the pass rate.

## Planned secondary outcomes

| Cases | Without | With | Change | p |
|:---|---:|---:|---:|---:|
| `change` (8): needs a fragment | 0.0% | 91.7% | +91.7 pts | 0.008 |
| `no-fragment` (6): must not get one | 100.0% | 100.0% | 0.0 pts | 1.000 |

## Guardrails

| | Without | With |
|:---|---:|---:|
| Cost per trial | $0.0297 | $0.0329 |
| Cost per passing trial | $0.0495 | $0.0341 |
| Mean turns | 4.6 | 5.8 |

The skill adds about 11% to the cost of a trial and one more turn. Per passing trial it is cheaper, because far fewer trials fail.

## What the transcripts show

I read the failed trials, as the pre-registration requires. No grader was wrong and no case was changed, so there is no before-and-after to report.

- **Without the skill, the code was always right.** In all 24 `change` trials the agent fixed the code and the test passed. It never edited `CHANGELOG.md` and never touched a test. It failed only on the fragment: 23 times it added none, and once it added `changes/remove-shout.md`, without the type in the name. The repo's hints (a `changes/` folder, a note in `CHANGELOG.md`) were not enough.
- **With the skill, it loaded on 22 of 24 `change` trials and on 0 of the 27 `no-fragment` and question trials.** The over-triggering I expected did not happen.
- **The two misses are the finding.** Both are `fix_reserve_stock`. The agent fixed the bug, then wrote that it had not added a changelog entry, that the repo has a `changelog-fragment` skill for that, and that I should say if I wanted one. It saw the skill and treated it as optional. Nothing in the contract says a fragment is required, and the skill's description says when to use it, not that it must be used.

## What I would change, and what this does not show

The fix to try next is one line in `AGENTS.md` saying every behaviour change needs a fragment, then the same ablation again. I have not run that.

- The gain on `change` is partly built in. The arm without the skill lacks the naming rule, as the pre-registration says. The run shows the size of the gap on these cases, and that the agent does not infer the rule from the repo.
- 20 cases on one small repo, one model, one day. It does not say the skill would help on another codebase or with another model.
- I wrote the skill, the cases and the grader. The check against that is the transcript reading above and the solvability test, not an independent reviewer.
