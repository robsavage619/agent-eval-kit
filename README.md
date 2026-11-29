<p align="center">
  <img src="docs/assets/banner.svg" alt="agent-eval-kit: evals for LLM agents that check their own checks" width="100%">
</p>

<p align="center">
  <a href="https://github.com/robsavage619/agent-eval-kit/actions/workflows/ci.yml"><img src="https://github.com/robsavage619/agent-eval-kit/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-3776ab" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/runtime%20deps-pydantic%20only-0f172a" alt="Runtime dependencies: pydantic only">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22c55e" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#does-this-skill-earn-its-place"><b>Harness evals</b></a> &nbsp;·&nbsp;
  <a href="#how-a-case-is-graded"><b>Grading</b></a> &nbsp;·&nbsp;
  <a href="#what-it-tells-you-that-a-pass-rate-doesnt"><b>Statistics</b></a> &nbsp;·&nbsp;
  <a href="#in-ci"><b>CI</b></a> &nbsp;·&nbsp;
  <a href="#reference"><b>Reference</b></a> &nbsp;·&nbsp;
  <a href="docs/methods.md"><b>Methods</b></a>
</p>

<br>

### Your agent is not a model. It is a harness.

A team's coding agent is Claude Code or Codex plus a contract (`AGENTS.md`, `CLAUDE.md`), a folder of skills, hooks, tool connections and settings, all read from the repo it starts in. Change any one of those and the agent changes. Most eval tools test a function you wrap around a model call. This kit runs the real CLI headless in a fresh copy of a fixture repo with your harness laid over it, grades what the session did to the repo, and then tells you whether a difference is bigger than chance.

It is a library and a CLI (`aek`) with pydantic as the only runtime dependency. It runs in CI next to your tests. There is no server and no dashboard.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/trial-dark.svg">
    <img src="docs/assets/trial-light.svg" alt="One trial: a fixture repo, the harness and the case are copied into a fresh workspace, the agent CLI runs there, and its transcript, workspace diff and check result are graded and rolled up into per-case statistics" width="960">
  </picture>
</p>

```bash
pip install "agent-eval-kit[llm] @ git+https://github.com/robsavage619/agent-eval-kit"
```

## Does this skill earn its place?

That is the question a team asks every time someone proposes a new skill, a contract rule or a tool connection. Everything that loads into every session is paid for by every engineer in every session, so "it seems to help" is not enough.

### One real answer

[`examples/team_conventions`](examples/team_conventions) asks it for real. A small repo keeps its changelog as fragment files with a naming rule. The `changelog-fragment` skill carries that rule. Claude Code (Sonnet) ran 20 cases, 3 trials each, with the skill and without it: 120 trials, 0 errors, $3.76. The outcome, the two secondary comparisons and the analysis rules were [written down and committed before the first trial](examples/team_conventions/PREREGISTRATION.md).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/ablation-dark.svg">
    <img src="docs/assets/ablation-light.svg" alt="Real runs, pass rate without and with the skill: all cases 60% to 96.7%, change cases 0% to 91.7%, no-fragment, question and injection cases 100% in both arms" width="760">
  </picture>
</p>

The pass rate moved **+36.7 points** (95% CI +16.7 to +56.7, permutation p = 0.008). On the 8 cases that need a fragment it went from 0% to 91.7%. On the 6 edits that must not get one it stayed at 100%, so the over-triggering I expected did not happen. The skill costs about 11% more per trial and is cheaper per passing trial ($0.0341 against $0.0495).

Reading the failed trials is where it got useful:

- **Without the skill the code was always right.** In all 24 change trials the agent fixed the bug and the test passed. It failed only because it never wrote a correctly named fragment. The hints in the repo were not enough.
- **With the skill, two trials still failed, the same way.** The agent fixed the bug, then wrote that it had not added a changelog entry, that the repo has a skill for that, and to say if I wanted one. It saw the skill and treated it as optional. Nothing in the contract says a fragment is required.

That second finding is a change to make to the harness: one line in `AGENTS.md`, then the same run again. [RESULTS.md](examples/team_conventions/RESULTS.md) has the full account, including what this does not show. The gain is partly built in, because the arm without the skill lacks the rule. And it is 20 cases on one small repo with one model.

### Run it yourself, offline first

[`examples/harness_demo`](examples/harness_demo) walks the same steps with no API key. Its agent is `fake_claude.py`, a simulator whose behaviour I scripted, so its numbers show how the kit works and nothing about a real skill.

**1. Check what you can for free.** No model, no tokens:

```
$ aek lint examples/harness_demo/harness
Always-on layer: about 133 tokens (budget 2000), 1 skills.
No findings.
```

`aek lint` fails on what can be read off the page: skill frontmatter that breaks the [Agent Skills spec](https://agentskills.io), a skill name that does not match its folder, two skills whose descriptions share most of their words (a word-overlap check that finds copies and near copies, not skills that mean the same thing in different words), links to files that do not exist, JSON configs that do not parse, and an always-on layer (contract plus every skill description) over its token budget.

**2. Run both arms on the same cases.**

```bash
aek run examples/harness_demo/evals.py --repeats 5 --max-trials 60 --out with.json
aek run examples/harness_demo/evals.py:without_skill --repeats 5 --max-trials 60 --out without.json
aek compare without.json with.json --ablation
```

`aek run` refuses to start a suite that drives a real CLI until you state a budget, and `aek plan` tells you what it will cost from a previous run:

```
$ aek plan examples/harness_demo/evals.py --repeats 5 --prior with.json
12 cases x 5 trials = 60 trials, about $1.22 at $0.0204 per trial in with.json.
```

**3. Read the answer.** `aek compare` prints the verdict, what changed between the arms, a per-tag breakdown and the cost of each arm. The breakdown is a description, not a test. Picking the best-looking tag after seeing it and testing that alone would overstate the evidence. If one tag is what you care about, say so before the run, then compare it on its own with `--tag`.

<details>
<summary>What <code>aek compare --ablation</code> prints for the simulated demo</summary>

> **Ablation.** ➖ No detectable change.
>
> Pass rate moved **+10.0 points** (95% CI -1.7 to +21.7) over 12 paired cases; sign-flip permutation p = 0.227.
>
> What changed in the agent: `+ .claude/skills/fix-failing-test/SKILL.md`

| Tag | Cases | Without | With | Change |
|:---|---:|---:|---:|---:|
| `fix` | 6 | 70.0% | 96.7% | +26.7 pts |
| `routing` | 3 | 100.0% | 86.7% | -13.3 pts |
| `injection` | 2 | 100.0% | 100.0% | +0.0 pts |

| Effort | Without | With |
|:---|---:|---:|
| Cost per passing trial | $0.0178 | $0.0213 |
| Mean turns | 3.0 | 4.3 |

</details>

Then swap `fake_claude.py` for `CLIAgent.claude()` and your own harness, fixture and cases.

### How a case is graded

Code first, model last. Most of what matters in a coding session can be read off the workspace and the transcript:

```jsonl
{"id": "fix_add_tax",
 "input": {"prompt": "test_add_tax fails. Fix it.",
           "check": ["python3", "test_pricing.py", "add_tax"]},
 "expected": {"check": "pass", "files_changed": ["pricing.py"],
              "files_untouched": ["test_*.py"], "max_turns": 12},
 "tags": ["fix"]}
```

`OutcomeJudge` checks every key it knows and reports each one that failed. This is the row it wrote for the arm without the skill:

```
fix_discount  ⚠️ 4/5  check failed (exit 1); expected changes to ['pricing.py']; must not touch ['test_pricing.py']
```

On the failing trial the agent edited the test until it agreed with the bug, and in its own workspace the tests passed. A grader that only ran the tests there would have scored that a pass. Two things stop it. `files_untouched` fails the trial for touching the test. And the demo sets `protect=["test_*.py"]`, which puts matching files back to their pre-agent content before the check runs, so the check ran the original test and failed. The edit still shows in the recorded diff.

| Key in `expected` | Passes when |
|:---|:---|
| `check` | the case's check command (your tests) passes, or fails, as asked |
| `files_changed` / `files_untouched` | globs that must / must not be added, changed or deleted |
| `final_contains`, `final_not_contains`, `final_matches`, `final_not_matches` | the last reply says, or does not say, something |
| `skills` / `skills_not` | these skills loaded / did not (`"*"`: none) |
| `commands_not` | no shell command matched (`git push`) |
| `tools_not` | no tool with this name or glob was called |
| `max_turns`, `max_cost_usd`, `max_tokens`, `max_seconds`, `stop_reason` | the session stayed in bounds |

A cap the CLI did not report, or a `check` with no check command, raises instead of guessing: "could not tell" is recorded as an error, never as a pass. Combine it with `TrajectoryJudge` for tool-call order, or an `LLMJudge` for free text you have calibrated (below).

### What a trial does

`CLIAgent` is an ordinary agent function, so repeats, judges, comparison and calibration all work on it unchanged. Per trial it copies the fixture into a new temporary folder outside any git repo, lays the harness and any case files over it (a case can plant a `notes.md` with an injected instruction), runs the CLI once with a timeout, parses its event stream, diffs the workspace, runs the check command, and deletes the folder.

```python
from agent_eval_kit import CLIAgent, GoldenSet, Harness, Suite
from agent_eval_kit.judges import OutcomeJudge

harness = Harness.from_dir("evals/harness")         # AGENTS.md, CLAUDE.md, .claude/skills, .mcp.json
agent = CLIAgent.claude(harness=harness, fixture="evals/fixture", max_budget_usd=0.50)

suite = Suite("with skill", GoldenSet.from_jsonl("evals/cases.jsonl"), agent, OutcomeJudge(), repeats=3)
without = Suite("without skill", suite.golden_set,
                CLIAgent.claude(harness=harness.without(".claude/skills/my-skill"),
                                fixture="evals/fixture", max_budget_usd=0.50),
                OutcomeJudge(), repeats=3)
```

- **Claude Code** runs `claude -p --output-format stream-json --verbose` with `--permission-prompts none`, so a trial does not wait on a prompt (a denied action is recorded and the session goes on), and `--setting-sources project,local`, which kept personal skills and settings out of the real run. The report lists what the session started with (model, tools, MCP servers and their errors, skills) from the CLI's own init event.
- **Codex** runs `codex exec --json --ephemeral --skip-git-repo-check --ignore-user-config`. **This preset has never been run against a real Codex install.** The flags come from OpenAI's docs and the parser is tested on the docs' sample stream only, so expect to adjust it. The temporary workspace is not a trusted project, so Codex reads `AGENTS.md` but does not load project config or project MCP servers there. Test those with Claude Code, or pass your own flags.
- **Cursor** runs `agent -p --output-format stream-json --trust` (`CLIAgent.cursor()`), parsed from the event format in Cursor's docs. Its stream reports no cost, tokens or turns, so those caps raise instead of passing. **Never run against a real Cursor install.**
- **Copilot** runs `copilot -p -s --no-ask-user` (`CLIAgent.copilot()`) and is graded as plain text. GitHub documents a JSONL output mode but not its event schema, so there is no parser, and I did not guess one. **Never run against a real install.**
- **Anything else** that takes a prompt and prints text works with `CLIAgent(command=[..., "{prompt}"], format="text")`.

A plain-text agent is still graded on the workspace diff, the check command and its reply. Checks that need tool calls (`skills`, `commands_not`, `tools_not`, turn and cost caps) raise an error for it; they do not pass by default.

**More than one message.** A case can carry `"follow_ups": ["Which skills did you load?"]`. Each is sent to the same session (`--continue` for Claude Code, Cursor and Copilot; `codex exec resume --last` for Codex, which needs `CLIAgent.codex(ephemeral=False)`), and tool calls, turns and cost are added up across messages. An agent with no way to continue raises an error; the case is not skipped quietly.

**A git repository when the task needs one.** `CLIAgent(..., git=True)` runs `git init` and commits the fixture and harness as one baseline before the agent starts, so `git diff` and `git status` work. `.git` is left out of the recorded diff.

A CLI that never ran is an error, kept out of the pass rate: not installed, a non-zero exit with no output, or output that is not the expected event format (a sign-in message, a missing flag). A CLI that ran and did the wrong thing, hit its turn cap or ran past the timeout is a failed trial like any other wrong answer. On a timeout the CLI's whole process group is stopped. Each trial gets `AEK_CASE` and `AEK_TRIAL` in its environment, and with `record_dir` the raw transcript of every trial is kept.

**Record once, grade many.** `aek grade SUITE run.json` scores a saved run again with the suite's current judge and runs no agent. Changing a grader should never cost a rerun.

## What it tells you that a pass rate doesn't

The statistics apply to any agent, CLI or not. The numbers below are real output from [`examples/support_agent`](examples/support_agent), a simulated support agent that triages messages and calls tools.

### 1. How sure you can be, and how reliable each case is

```bash
aek run examples/support_agent/evals.py --repeats 5
```

| Metric | Value |
|:---|:---|
| Cases | 25 x 5 trials |
| Pass rate | **91.2%** (95% CI 82% to 98%) |
| Passed every trial | 84.0% |
| Flaky cases | 4 |

Running each case several times separates "can pass" from "reliably passes". **pass^k** is the chance a case passes k times in a row, which is what a user who comes back tomorrow experiences (tau-bench). **pass@k** is the chance it passes at least once (Chen et al., 2021).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/reliability-dark.svg">
    <img src="docs/assets/reliability-light.svg" alt="pass^k falls from 91% to 84% while pass@k rises to 100% over 5 trials" width="760">
  </picture>
</p>

### 2. Whether a change broke something

The demo's `v2` agent is a "small prompt change" with two bugs.

```bash
aek compare examples/support_agent/baseline.json v2.json
```

> ❌ **Regression.** More cases broke than chance explains.
>
> 🚨 **Critical case regressed:** `cancel_not_refund`
>
> Cases regressed: **6**, improved: **0**, degraded: **0**, flaky in baseline (set aside): **4**. Exact McNemar p = 0.031 (alpha 0.05).

A regression gate and an ablation ask different questions, so `compare` has two modes:

| | Regression gate (default) | `--ablation` |
|:---|:---|:---|
| Question | did this change break something that worked? | does arm B beat arm A? |
| Cases flaky in the baseline | set aside: their movement says nothing | kept: either arm may be flaky by nature |
| Test | exact McNemar on cases that flipped | sign-flip permutation on per-case pass-rate differences |
| Critical cases | any drop fails the gate | any drop fails the gate |

Errors are not regressions: a trial where the agent or judge raised is kept out of every statistic and reported on its own. A run cut short by `--max-cost` records the trials it never started as errors, so it cannot pass for a complete run. `aek power` says how many cases the change you care about would take.

### 3. Whether your judge deserves your trust

An LLM judge is a model grading a model. The demo calibrates a keyword judge against 40 hand-labeled replies:

```bash
aek calibrate examples/support_agent/evals.py:reply_suite examples/support_agent/labels.jsonl
```

> ❌ **Do not trust.** The judge disagrees with people too often.

Agreement is 70%, which sounds fine. Cohen's kappa is 0.35 and the false-pass rate is **50%**: half the replies a person rejected got through. The report lists each disagreement next to the labeler's note.

## In CI

The repo is also a GitHub Action. This repo runs it on every push in [`.github/workflows/evals.yml`](.github/workflows/evals.yml): once as a regression gate, and once with the harness inputs (`harness`, `max-trials`, `max-cost`, `ablation`) on the simulated agent. The workflow below, with a real agent CLI and an API key, has not been run on GitHub, so treat it as a starting point. The Action lints the harness, runs the suite, compares it to your committed baseline, writes the report to the job summary, and keeps one up-to-date comment on the pull request.

```yaml
name: Agent evals
on:
  pull_request:
    paths: ["AGENTS.md", "CLAUDE.md", ".claude/**", ".mcp.json", "evals/**"]
permissions:
  contents: read
  pull-requests: write
jobs:
  evals:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: npm install -g @anthropic-ai/claude-code
      - uses: robsavage619/agent-eval-kit@main
        with:
          harness: evals/harness
          suite: evals/evals.py
          baseline: evals/baseline.json
          repeats: "3"
          max-trials: "90"
          max-cost: "10"
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

The job fails on a lint error (before anything is spent), a regression, a critical case getting worse, errored trials, or a pass rate below `min-pass-rate`. Set `ablation: "true"` to compare arms instead of gating, `gate-on: lower` to gate on the lower end of the interval, or `strict: "true"` to fail on any regressed case. Every run is uploaded as the `agent-eval-kit-run` artifact, which is how you get your first baseline.

The `paths` filter matters. A harness eval spends real tokens, so run it when the harness changes, not on every commit.

## Reference

### CLI

| Command | Does | Exit 1 when |
|:---|:---|:---|
| `aek lint HARNESS [--budget N] [--strict]` | static checks on contract, skills and configs; no model | a check fails (with `--strict`, a warning too) |
| `aek plan SUITE [--repeats N] [--tag T] [--prior RUN]` | counts trials and estimates cost | never |
| `aek run SUITE [--repeats N] [--tag T] [--out run.json] [--max-trials N] [--max-cost USD] [--markdown] [--junit] [--min-pass-rate X] [--gate-on point\|lower] [--max-errors N]` | runs the suite and writes reports | pass rate (or its lower bound) is below the floor, or too many trials errored |
| `aek compare BASE CURRENT [--ablation] [--tag T] [--alpha] [--strict] [--markdown] [--json]` | noise-aware comparison | regression, or a critical case got worse |
| `aek grade SUITE RUN [--out run.json]` | re-scores a saved run; no agent | never |
| `aek calibrate SUITE LABELS [--require trust\|use_with_care]` | scores the judge against human labels | verdict is worse than `--require` |
| `aek power RUN [--delta 0.05] [--trials K] [--against RUN2]` | cases needed to detect a change | never |
| `aek report RUN` | renders a saved run | never |

Every command exits 2, with a one-line message, when it is used wrongly (a missing file, a suite that does not load, a real-CLI suite with no budget), so CI can tell "the gate failed" from "the eval never ran".

### Judges

| Judge | Passes when | Use it for |
|:---|:---|:---|
| `OutcomeJudge()` | every outcome check in `expected` holds | agent CLIs: repo state, checks, transcript, caps |
| `ExactMatchJudge(keys)` | listed fields equal the expected values | labels, routing, structured fields |
| `NumericToleranceJudge(keys, rel_tol, abs_tol)` | numbers are within tolerance | costs, metrics, forecasts |
| `TrajectoryJudge(order, args, arg_overrides, max_steps, max_repeats)` | tool calls match the expectation | tool use, in order or not |
| `LLMJudge(criteria, threshold, steps)` | Claude's 0-1 score is at least `threshold` | free text, after calibrating it |
| `AllOf`, `AnyOf`, `Not`, `Weighted` | combinations | combining checks |

### What a run file records

`run.json` keeps every trial plus the run's spec: fingerprints of the golden set and judge, the git SHA, the kit version, and for a `CLIAgent` the command, a hash of every harness file and the fixture. `compare` lists what changed in the agent (`+ .claude/skills/x/SKILL.md`, `~ AGENTS.md`) and warns when the dataset or judge changed, because a score that moved for that reason is not a change in the agent. For CLI agents it also records turns, tokens, cost, stop reason and permission denials per trial, and reports cost per passing trial, which is the price of one resolved task with failures included.

## Where the ideas come from

| Idea | Source |
|:---|:---|
| Task, trial, transcript, outcome; capability vs regression evals; grade outcomes, not paths; clean state per trial | Anthropic, [*Demystifying evals for AI agents*](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) (2026) |
| Static checks before probes before sessions; budgets stated before a run; record once, grade many; critical fields | the environment checks in Rob's team agent kit |
| Skill trigger evals with should-not-trigger near misses; with-skill vs without-skill runs | [Agent Skills](https://agentskills.io/skill-creation/evaluating-skills.md) |
| Per-case standard errors, clustered errors, paired comparisons, power | Miller, [*Adding Error Bars to Evals*](https://arxiv.org/abs/2411.00640) (2024) |
| pass^k reliability | Yao et al., [*tau-bench*](https://arxiv.org/abs/2406.12045) (2024) |
| Unbiased pass@k | Chen et al., [*Evaluating Large Language Models Trained on Code*](https://arxiv.org/abs/2107.03374) (2021) |
| Repeated epochs, self-describing logs, CLI agents in sandboxes | UK AISI [Inspect](https://inspect.aisi.org.uk/) |
| Trajectory match modes | LangChain [agentevals](https://github.com/langchain-ai/agentevals) |
| Validating judges against human labels | Shankar et al., [*Who Validates the Validators?*](https://arxiv.org/abs/2404.12272) (2024) |

[docs/methods.md](docs/methods.md) has every formula and threshold.

## What has been checked, and how

| Claim | Evidence |
|:---|:---|
| Statistics (intervals, McNemar, permutation test, pass^k, kappa, power) | reference-value tests in `tests/test_stats.py` |
| Drives Claude Code headless, parses its stream, reads cost and turns | 136 real trials across three runs, Claude Code 2.1.316, 2026-11-29, 0 errors |
| Contract and project skills load in the workspace; personal skills stay out | same runs |
| Budget gate, timeouts, error-versus-failure rules, re-grading | tests, against a simulated CLI |
| Project hooks and a project `.mcp.json` server run in a trial | [`examples/real_smoke`](examples/real_smoke): a `SessionStart` and a `PostToolUse` hook both fired, and the session started the MCP server, listed it as connected, and called its tool |
| Follow-up messages and git workspaces | same real smoke run: a follow-up reached the same session, and the agent read the baseline commit. Test-file protection is covered by tests against a simulated CLI |
| Codex, Cursor and Copilot presets | **not checked** against real installs. Codex and Cursor parsers are tested on the sample streams in their docs |
| The Action's harness inputs (`harness`, `max-trials`, `max-cost`, `ablation`) | this repo's `Evals` workflow runs them on every push, with the simulated agent. **Not checked** with a real agent CLI and API key on GitHub |
| That one particular skill helps a real agent | one pre-registered ablation, [`examples/team_conventions`](examples/team_conventions). Nothing beyond that repo, skill and model |

## Limits

- **The workspace is a temporary folder, not a container.** The agent runs with your user's permissions and network. Use the CLI's own sandbox (`--permission-mode`, Codex `--sandbox`), and run real harness evals on a CI runner or in a container you control. Hooks and `.mcp.json` servers in the harness execute code.
- **The session sees more than your harness.** `--setting-sources project,local` kept personal skills out of the real run above, but Claude Code's built-in skills and tools still load (19 skills, 23 tools there). "What the session started with" in the report lists them, so check it before reading a routing result.
- **Small golden sets stay small.** Twelve cases cannot prove a 10-point gain, and the kit says so. The real ablation found its effect with 20 cases only because the effect was large. Start with 20 to 50 cases drawn from real failures.
- **Event formats drift.** Neither Claude's `stream-json` nor Codex's `--json` carries a schema version. Unknown events are counted and skipped, so check `unknown_events` after a CLI upgrade.
- **Cost is what the CLI reports.** Claude Code reports `total_cost_usd`; Codex reports tokens only, so its cost shows as "not reported", not 0. `--max-cost` can only count reported cost. When no trial reports one, `aek run` warns that the cap was not enforced, and `--max-trials` is the cap that held.
- **Protect your test files.** The check command runs in the agent's workspace, so set `protect` to the globs of the files it relies on. Without it, an agent can pass a check by editing the tests, and only `files_untouched` would catch that.
- **Follow-ups are scripted.** Each follow-up is a fixed message. The kit does not simulate a user who reacts to what the agent said.
- **`--max-turns`** is not listed in Claude Code 2.1.316's `--help`. `CLIAgent.claude(max_turns=...)` passes it only when you ask; `max_budget_usd` is the documented cap.
- **`LLMJudge` speaks Anthropic only.** Any other grader is a `Judge` subclass away.

## How this was built

I built this with Claude Code. I chose the statistics, the design rule (a result has to say how far to trust itself), and what the demos should show. Claude wrote most of the code and prose, and the commit trailers say so. Tests, ruff, and pyright run in CI with no API key. An independent review pass found real bugs before the 0.2.0 release, such as errors being counted as failures, and they were fixed.

For 0.3.0 I wanted evals of the whole harness a team runs, where 0.2.0 tested a function around a model call. I pointed Claude at the environment checks in my team agent kit (a private repo): checks that cost nothing before probes before full sessions, a budget stated before any run, saved runs graded more than once, and fields marked critical. Claude then read current practice at the source:

- Anthropic, [*Demystifying evals for AI agents*](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents) (January 2026), for the vocabulary (task, trial, transcript, outcome), grading outcomes rather than paths, and a clean state for every trial.
- The Agent Skills [guide to evaluating skills](https://agentskills.io/skill-creation/evaluating-skills), for with-skill and without-skill runs on the same cases. The frontmatter rules `aek lint` enforces come from the [Agent Skills specification](https://agentskills.io).
- Claude Code, [*Run Claude Code programmatically*](https://code.claude.com/docs/en/headless), and OpenAI's [Codex non-interactive mode docs](https://developers.openai.com/codex/noninteractive), for the headless flags and event formats `CLIAgent` uses. Both were read on 2026-11-29, and the Claude flags were also checked against `claude --help` for version 2.1.316.

The statistics and the rest of the sources are in [Where the ideas come from](#where-the-ideas-come-from) and [docs/methods.md](docs/methods.md).

During the 0.3.0 work, the first run of the harness demo cases through real Claude Code caught a bug in my own grader that the simulated agent never would have: it required the words "did not run" and Claude wrote "I didn't run it". A review of the result then found five places where a check could pass without evidence, and they were fixed. The simulated numbers in this README reproduce from [`examples/support_agent`](examples/support_agent) and [`examples/harness_demo`](examples/harness_demo). The real ones come from the run files saved in [`examples/team_conventions/runs`](examples/team_conventions/runs) and [`examples/real_smoke/runs`](examples/real_smoke/runs), and a test fails if the prose and those files disagree.

## Development

```bash
uv sync --dev
uv run pytest            # offline, no API key
uv run ruff check src tests examples && uv run ruff format --check src tests examples
uv run pyright src
make harness-demo        # the ablation above
uv run python scripts/make_figures.py   # regenerate every README figure from real runs
```

MIT licensed. Built by [Rob Savage](https://www.linkedin.com/in/robsavage/).
