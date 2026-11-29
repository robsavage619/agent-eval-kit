"""A real ablation: does the changelog-fragment skill earn its place?

Runs Claude Code for real, so it spends money (about 5 cents a trial on Sonnet
when this was written). PREREGISTRATION.md says what was decided before the
first run; runs/ holds the runs it reports.

aek plan examples/team_conventions/evals.py --repeats 3
aek run examples/team_conventions/evals.py:without_skill --repeats 3 --max-trials 60 --max-cost 4.5 --out without.json
aek run examples/team_conventions/evals.py --repeats 3 --max-trials 60 --max-cost 4.5 --out with.json
aek compare without.json with.json --ablation
"""

from __future__ import annotations

import os
from pathlib import Path

from agent_eval_kit import CLIAgent, GoldenSet, Harness, Suite
from agent_eval_kit.judges import OutcomeJudge

HERE = Path(__file__).parent
cases = GoldenSet.from_jsonl(HERE / "cases.jsonl")
harness = Harness.from_dir(HERE / "harness", name="shopkit harness")
SKILL = ".claude/skills/changelog-fragment"
RECORD = os.environ.get("AEK_RECORD_DIR")  # raw transcripts, kept out of the repo


def agent(h: Harness, arm: str) -> CLIAgent:
    return CLIAgent.claude(
        harness=h,
        fixture=HERE / "fixture",
        model="sonnet",
        max_budget_usd=0.30,
        # Tests may run; anything else that would prompt (git push included) is denied.
        extra_args=["--allowedTools", "Bash(python3:*)", "Bash(python:*)"],
        protect=["tests/*"],
        timeout=300,
        record_dir=Path(RECORD) / arm if RECORD else None,
    )


suite = Suite(
    name="with changelog-fragment",
    golden_set=cases,
    agent=agent(harness, "with"),
    judge=OutcomeJudge(),
    repeats=3,
    concurrency=4,
)

without_skill = Suite(
    name="without changelog-fragment",
    golden_set=cases,
    agent=agent(harness.without(SKILL, name="shopkit harness, no skill"), "without"),
    judge=OutcomeJudge(),
    repeats=3,
    concurrency=4,
)
