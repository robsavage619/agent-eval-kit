# agent-eval-kit

Rob's global conventions (`~/.claude/CLAUDE.md`) apply; this file is the project overlay.

A Python package (`agent_eval_kit`, 0.3.0) and CLI (`aek`) for golden-set evals of LLM agents that report how far to trust their own numbers: confidence intervals, repeated trials with pass^k / pass@k, noise-aware run comparison (exact McNemar, critical-case gating, minimum detectable effect), judge calibration against human labels, and trajectory (tool-call) evals. Public GitHub repo (`robsavage619/agent-eval-kit`); users are developers wiring it into their own CI. The repo root is also a composite GitHub Action (`action.yml`).

## Commands

- Tests: `uv run pytest -q` (offline, no API key).
- Lint: `uv run ruff check src/ tests/ examples/` and `uv run ruff format --check src/ tests/ examples/`.
- Types: `uv run pyright src/`.
- Demo (no API key): `uv run aek run examples/support_agent/evals.py --repeats 5`, `...evals.py:suite_v2`, `aek compare examples/support_agent/baseline.json <run.json>`, `aek calibrate examples/support_agent/evals.py:reply_suite examples/support_agent/labels.jsonl`.
- README figures: `uv run python scripts/make_figures.py` regenerates `docs/assets/{reliability,ablation,trial}-{light,dark}.svg`: reliability from `examples/support_agent/baseline.json`, ablation by running the harness demo. `banner.svg` is hand-drawn.
- Not run in CI: `make cost-anomaly` and the NL-to-SQL example (need `ANTHROPIC_API_KEY`, paid calls; NL-to-SQL also needs the Chinook DB).

## Layout

- `src/agent_eval_kit/stats.py`: Wilson, exact McNemar, bootstrap, kappa, pass^k / pass@k, clustered SE, power. Every function has a reference-value test in `tests/test_stats.py`.
- `harness.py`: `run_evals()` (repeats, per-case cost scope, agent/judge errors captured, `max_cost_usd`), `regrade()`, `EvalRun` (with `effort()`), `CaseSummary`, `RunSpec` (records `agent.describe()`).
- `workspace.py`: `Harness` (overlay folder, `without()` for ablations, file manifest), `make_workspace()`, snapshot and diff.
- `cli_agent.py`: `CLIAgent` and its `claude()` / `codex()` / `cursor()` / `copilot()` presets. Runs a real agent CLI per trial in a fresh temp workspace, with optional `follow_ups`, `protect` (restore test files before the check) and `git=True`. A CLI that never ran, or printed nothing in the expected format, raises (error); anything it did is a result. Only the Claude preset has been run for real.
- `transcript.py`: `parse_claude()` (stream-json), `parse_codex()` (`exec --json`), `parse_cursor()` (stream-json) into one `Transcript`; `merge()` joins follow-up turns. Unknown events are counted, never fatal. Do not write a parser for a format whose schema you have not read at source (Copilot's is undocumented).
- `lint.py`: `lint_harness()`, the free Level 1 checks (Agent Skills frontmatter, rival descriptions, dead links, JSON, always-on token budget).
- `compare.py`: `compare_runs()` (`mode="regression"` McNemar gate, or `"ablation"` sign-flip permutation on per-case pass rates), `agent_diff()`, `min_flips()`; `regression.py`: the 0.1 `diff_runs()`, kept for compatibility.
- `calibration.py`: `calibrate_judge()`, `load_labels()`.
- `trajectory.py`: `TrajectoryJudge`, `extract_tool_calls()`, `Step`.
- `judges/`: `OutcomeJudge` (repo state, check command, transcript, caps; raises `JudgeError` on "could not tell"), `ExactMatchJudge`, `NumericToleranceJudge`, `LLMJudge`, `AllOf`/`AnyOf`/`Not`/`Weighted`; `base.py` holds `describe()`/`fingerprint()`.
- `reporters/`: markdown (run, comparison, calibration) and JUnit.
- `suite.py`: `Suite` (`spends` for real CLIs) and `load_suite("path.py:var")`; `cli.py`: `aek lint|plan|run|compare|grade|calibrate|power|report`.
- `examples/team_conventions/`: the real, pre-registered ablation (Claude Code, 20 cases, with and without `changelog-fragment`). `runs/*.json` are real run files; `PREREGISTRATION.md` is never edited; `RESULTS.md` and the README quote the runs, and `tests/test_team_conventions.py` fails if they disagree. Re-running it costs about $4.
- `examples/real_smoke/`: four real yes/no trials (project hooks, project MCP server, follow-up, git workspace) with their saved run.
- `examples/harness_demo/`: offline harness ablation. `fake_claude.py` prints real Claude stream-json and edits the workspace; `harness/` with and without the `fix-failing-test` skill; 12 cases.
- `examples/support_agent/`: offline demo (simulated agent, v1 and v2, 25 cases, 40 labels, committed `baseline.json`). `examples/cost_anomaly_agent/` and `nl_to_sql_agent/` call real models.
- `docs/methods.md`: every formula and threshold, with references. Keep it in sync with `stats.py`, `compare.py`, `calibration.py`.

## Load-bearing rules

- Statistics are computed on per-case summaries, never pooled trials. Do not change that without updating `docs/methods.md`.
- `pydantic` is the only runtime dependency; `anthropic` is the `llm` extra and is imported lazily in `LLMJudge`.
- `LLMJudge` computes pass/fail from the score in code and raises `JudgeError` on unparseable replies; never turn that back into a silent 0.
- Regenerate `examples/support_agent/baseline.json` and the README chart whenever demo behaviour or report format changes, and update the README numbers to match real output.
- Never `cd` into a fixture or harness folder (Claude Code leaves a `.claude/` folder there, which then leaks into every trial), and never let a formatter touch a fixture: `examples/*/fixture` is excluded from ruff.
- Do not call the Anthropic API from tests, and do not run a real agent CLI from tests: use `examples/harness_demo/fake_claude.py`.
- `aek run` refuses a `CLIAgent` suite without `--max-trials`. Keep that gate; budgets are stated before anything spends.
- Prose (README, docs) follows Rob's human-voice rules: no em dashes, no hype words.
- Every README claim needs evidence. Keep the "What has been checked, and how" table current: a real run, a test, or "not checked". Numbers from `fake_claude.py` are simulated and must be labelled so; never present a post-hoc subgroup p-value as a finding.

## Git

Conventional commits. Work on a branch and ask before pushing.
