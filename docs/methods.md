# Methods

The statistics behind each number in a report, and the choices made along the way. Every function named here lives in `src/agent_eval_kit/stats.py` and has a test with a reference value.

## The unit of analysis is the case

A run of 25 cases with 5 trials each produces 125 results, but it is still 25 pieces of evidence. Trials of the same case share an input and usually an outcome, so treating them as independent makes every interval too narrow. Following Miller (2024), every statistic is computed on per-case summaries: a case's pass rate across its trials, and its mean score.

## Pass-rate interval

| Situation | Interval | Why |
|:---|:---|:---|
| one trial per case | Wilson score interval over cases | well behaved at small n and near 0% or 100%, where golden sets live |
| several trials per case, 10+ cases with some spread | percentile bootstrap over cases (2,000 resamples, seeded) | resamples whole cases, so correlated trials are not counted as extra evidence |
| several trials, fewer than 10 cases or no spread | Wilson over all trials | always contains the estimate; somewhat narrow, because trials of a case are correlated |
| cases share a `cluster` (2+ clusters) | mean +/- t(g - 1) x cluster-robust SE | cases from one template or scenario move together; t with g - 1 degrees of freedom because the number of clusters g is usually small |

The cluster-robust standard error sums residuals within each cluster before squaring, with the usual small-sample factor g / (g - 1). With one case per cluster it reduces to the ordinary standard error. With a single cluster there is nothing to estimate, and the run falls back to the unclustered interval.

## Errors

A trial where the agent or the judge raised an exception is an error, not a failure. Errors are kept out of every statistic (pass rate, intervals, comparison, calibration) and counted separately. `aek run` fails when more than `--max-errors` trials errored, so an outage stops the gate without being mistaken for the agent getting worse.

## Reliability: pass^k and pass@k

For a case with c passes in n trials, the unbiased estimates for k <= n are:

- pass^k = C(c, k) / C(n, k): the chance that k fresh trials all pass (Yao et al., tau-bench, 2024)
- pass@k = 1 - C(n - c, k) / C(n, k): the chance that at least one passes (Chen et al., 2021)

Both are averaged over cases. At k = 1 both equal the pass rate; at k = n, pass^k equals the share of cases that passed every trial. The gap between the two curves is a direct read on flakiness.

## Comparing two runs

Each case present in both runs gets a status:

- **flaky** if it passed some trials and failed others *in the baseline*. Its movement now says nothing about the change, so it is set aside.
- **regressed** if it passed a majority of baseline trials and fails a majority now. This includes a case that was solid and now passes only sometimes.
- **improved** for the reverse.
- **degraded** if it passed every baseline trial and now fails some, while still passing most.
- **error** if either run has no scored trials for it.
- **unchanged** otherwise. **new** and **removed** cases are listed but not scored.

The verdict is an exact two-sided McNemar test on regressed versus improved counts. Only cases that changed carry information about the difference between runs, which is why the test is paired. "Regression" requires p < alpha and more regressions than improvements. Degraded cases are reported but not counted in the test.

Cases tagged `critical` follow a stricter rule: any drop in pass rate fails the gate, whatever the status or p-value. That includes a critical case that was flaky in the baseline and got worse, which is deliberate: a critical case should not be flaky in the first place.

The report also gives the mean change in per-case score with a paired bootstrap interval. Miller notes the analytic paired standard error is usually enough; the bootstrap is kept because it is assumption-light and costs nothing at this size.

## Ablations: comparing two arms

`compare --ablation` answers a different question: does arm B (a harness with a skill) beat arm A (the same harness without it)? Setting aside cases that were flaky in the baseline is right for a regression gate, where the baseline is the trusted reference, and wrong here, where either arm may be flaky by nature. In the demo, six of the twelve cases are flaky in the arm without the skill, and they are exactly the cases the skill exists to fix.

So the ablation test uses every paired case. For each case, d = (pass rate in B) - (pass rate in A), from its trials. Under the null that the arms are the same, each d is as likely to be positive as negative, so every pattern of signs is equally likely. The two-sided p-value is the share of sign patterns whose |sum of d| is at least the observed one (`paired_permutation_p`). It is exact (all 2^m patterns) when at most 16 differences are non-zero, and Monte Carlo with a fixed seed (20,000 draws, (hits + 1) / (draws + 1)) beyond that. Cases with d = 0 carry no information and drop out. With differences of only +1 and -1, which is what one trial per case gives, it is the exact sign test, the same as McNemar on the flip counts.

The report gives the mean d with a paired bootstrap interval, the fewest differing cases the test needs before it can reach significance (6 at alpha 0.05, all in one direction), then the per-tag and per-case breakdown. The breakdown is descriptive and not tested: it exists because a change that helps one kind of request and hurts another averages to a weak signal, and the lead deciding needs to see both halves. Testing one tag on its own (`aek compare --ablation --tag change`) is a second comparison. It is only evidence if the tag was named before the run, and it should be reported as a secondary outcome. `examples/team_conventions/PREREGISTRATION.md` is a worked example: one primary outcome, two named secondary ones, and the rules for reading transcripts and fixing graders, all committed before the first trial.

## Grading agent sessions by outcome

`OutcomeJudge` checks repo state, the check command's exit code, the transcript, and caps, by code. Its score is the share of named checks that held; a case passes only when all hold. Two rules keep it honest:

- **Could not tell is not a pass.** A cap the CLI did not report (Codex reports no cost), a `check` expectation with no check command, or a skill, command or tool check on a plain-text agent (which reports no tool calls, so an empty list means "not observed") raises `JudgeError`. The trial is an error, outside every statistic, and the run fails on errors unless `--max-errors` allows them.
- **Infrastructure is not the agent.** A CLI that produced no output and exited non-zero, or whose output held no events of the expected format (a sign-in message, a missing flag), raises in the agent, so it is an error. A CLI that ran and then hit its turn cap, its budget or the timeout produced a result, and that result is graded like any other.

## Protected files, follow-ups and git

- **Protected files.** Files matching `protect` are put back to their pre-agent bytes after the workspace diff is recorded and before the check command runs. Files the agent added that match are removed. So the diff shows what the agent did, and the check runs against the files you wrote. `restored_before_check` lists what was put back.
- **Follow-ups.** Each message in a case's `follow_ups` is sent to the same session with the agent's `follow_up_command`. The transcript is the concatenation: tool calls and skills in order, turns, tokens and cost summed (a value no message reported stays "not reported"), and the final reply and stop reason from the last message. The workspace diff and the check come after the last message. A timeout ends the trial at that message.
- **Git.** With `git=True` the workspace gets `git init` and one commit of fixture plus harness before the first snapshot. `.git` is excluded from snapshots and diffs. A failure to set it up is an error, not a failed trial.

## Cost and budgets

For a `CLIAgent`, a trial's cost is what the CLI reports (`total_cost_usd` for Claude Code) plus anything recorded on the case's `CostTracker` scope. **Cost per passing trial** is total spend over passing trials: the price of one resolved task with the failures paid for too. Effort means (turns, tokens, seconds) are over trials that reported them; a value no trial reported shows as "not reported", never 0.

`aek run` refuses a suite whose agent is a real CLI until `--max-trials` is stated, and refuses a plan larger than it. `--max-cost` stops starting trials once spend reaches it; trials not started are errors, so a run cut short cannot pass for a complete one. The check runs when a trial starts, so with concurrency c the run can overshoot by up to c trials' cost. Use concurrency 1 for a hard cap. The cap counts reported cost only: a CLI that reports none (Codex, plain text) is never stopped by it, and `aek run` prints a warning saying so.

## Minimum detectable effect

A "no detectable change" is only as strong as the comparison's power, so the report states two limits.

**The paired test.** From Miller's sample-size formula, solved for the effect, the smallest true change in mean score a paired comparison of n cases catches 80% of the time at alpha 0.05 is

```
MDE = (z_0.975 + z_0.80) * sqrt( V / n )
```

where V is the variance of per-case score differences between the two runs. The observed differences already contain each run's sampling noise, so they are used as they are, not with noise added on top. When the runs barely differ that variance is close to zero, so V is floored at the noise expected between two runs of the same agent: the within-case trial variances divided by the trial counts, or, with one trial per case, 2p(1 - p) at a smoothed baseline pass rate (passes + 1) / (n + 2).

**The exact test.** The verdict comes from an exact McNemar test, which cannot reach p < 0.05 until at least 6 cases flip the same way. That is a floor in cases, not a power figure: a 5-point change in pass rate needs at least 6 / 0.05 = 120 cases before the test can see it at all.

`aek power` reports both and plans for the larger. Without a second run it does not know how differently a change moves individual cases; pass `--against` a candidate run (or `--diff-sd`) to include that term, which is often the largest.

## Judge calibration

Labels are (expected, actual, human_passed) triples. The judge scores each one, and the report builds a 2x2 table with "pass" as the positive class.

- **Agreement** with a Wilson interval.
- **Cohen's kappa**, because raw agreement flatters a judge when most outputs pass. A judge that passes everything agrees 90% of the time with a 90%-passing label set and has kappa 0.
- **False-pass rate**: the share of human-failed outputs the judge passed, with a Wilson interval. This is the error that lets bad output through a gate.
- **False-fail rate**: the share of human-passed outputs the judge failed.

Verdict rules, all adjustable in `calibrate_judge`:

| Verdict | Rule |
|:---|:---|
| insufficient_data | fewer than 30 labels |
| trust | kappa >= 0.8 and the upper 95% bound on the false-pass rate <= 10% |
| use_with_care | kappa >= 0.6 |
| do_not_trust | anything else |

The kappa bands are the common Landis and Koch reading (0.6 substantial, 0.8 almost perfect). They are conventions, not laws. Note the consequence of using the upper bound: a judge with zero false passes on 25 bad outputs still has an upper bound near 13%, so it cannot earn "trust" until it has been tested on about 35 bad outputs. That is deliberate.

Judge errors (an exception or an unparseable reply) are excluded from the table and reported separately. If more than 10% of examples error, the verdict is `insufficient_data` regardless of the rest. The report records the judge's fingerprint, so a verdict is tied to one exact configuration, and it warns when either class has too few labels to estimate its error rate.

## Fingerprints

A judge's fingerprint is a short SHA-256 of its class name and configuration (prompts, thresholds, models, nested judges, argument rules), leaving out live objects like API clients. A golden set's fingerprint hashes its cases. Both are stored in every run, and `compare` warns when they differ, because a score that moved because the dataset or the judge changed is not a regression in the agent.

A `CLIAgent` run also stores `agent.describe()`: the command, a hash of every harness file and of the fixture. `compare` lists the differences (`+` added, `-` removed, `~` edited), so an ablation report says exactly what changed between the arms.

## References

- Anthropic (2026). *Demystifying evals for AI agents.* anthropic.com/engineering/demystifying-evals-for-ai-agents.
- Good, P. (2005). *Permutation, Parametric, and Bootstrap Tests of Hypotheses.* Springer. (Sign-flip tests for paired data.)

- Miller, E. (2024). *Adding Error Bars to Evals: A Statistical Approach to Language Model Evaluations.* arXiv:2411.00640.
- Yao, S. et al. (2024). *tau-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains.* arXiv:2406.12045.
- Chen, M. et al. (2021). *Evaluating Large Language Models Trained on Code.* arXiv:2107.03374.
- Shankar, S. et al. (2024). *Who Validates the Validators? Aligning LLM-Assisted Evaluation of LLM Outputs with Human Preferences.* arXiv:2404.12272.
- Liu, Y. et al. (2023). *G-Eval: NLG Evaluation using GPT-4 with Better Human Alignment.* arXiv:2303.16634.
- Landis, J. R. and Koch, G. G. (1977). The measurement of observer agreement for categorical data. *Biometrics* 33(1).
- Newcombe, R. G. (1998). Two-sided confidence intervals for the single proportion. *Statistics in Medicine* 17(8).
