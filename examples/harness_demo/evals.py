"""Harness evals for a coding agent, offline. No API key: the agent is fake_claude.py.

The question a team actually asks: does the fix-failing-test skill earn its
place in every session? Run the same cases with and without it and compare.

aek lint examples/harness_demo/harness
aek run examples/harness_demo/evals.py --repeats 5 --max-trials 60 --out with.json
aek run examples/harness_demo/evals.py:without_skill --repeats 5 --max-trials 60 --out without.json
aek compare without.json with.json

To run the real thing, swap the agent for CLIAgent.claude(...) or CLIAgent.codex(...).
"""

from __future__ import annotations

import sys
from pathlib import Path

from agent_eval_kit import CLIAgent, GoldenSet, Harness, Suite
from agent_eval_kit.judges import OutcomeJudge

HERE = Path(__file__).parent
cases = GoldenSet.from_jsonl(HERE / "cases.jsonl")
harness = Harness.from_dir(HERE / "harness", name="team harness")
fake = [sys.executable, str(HERE / "fake_claude.py"), "-p", "{prompt}"]
fake += ["--output-format", "stream-json", "--verbose"]


def agent(h: Harness) -> CLIAgent:
    return CLIAgent(
        command=fake,
        format="claude",
        harness=h,
        fixture=HERE / "fixture",
        protect=["test_*.py"],  # tests go back to their original before the check runs
    )


suite = Suite(
    name="with fix-failing-test",
    golden_set=cases,
    agent=agent(harness),
    judge=OutcomeJudge(),
    concurrency=4,
)

without_skill = Suite(
    name="without fix-failing-test",
    golden_set=cases,
    agent=agent(harness.without(".claude/skills/fix-failing-test", name="team harness, no skill")),
    judge=OutcomeJudge(),
    concurrency=4,
)
