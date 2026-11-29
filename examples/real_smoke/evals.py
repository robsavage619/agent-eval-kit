"""Four real trials that check what the docs promise: project hooks run, a project
MCP server starts, a follow-up reaches the same session, and git=True gives a repo.

Spends a few cents. Each case is a yes/no finding, not a score:

aek run examples/real_smoke/evals.py --max-trials 4 --max-cost 1 --max-errors 4 --out smoke.json
"""

from __future__ import annotations

import os
from pathlib import Path

from agent_eval_kit import CLIAgent, GoldenSet, Harness, Suite
from agent_eval_kit.judges import OutcomeJudge

HERE = Path(__file__).parent
RECORD = os.environ.get("AEK_RECORD_DIR")

suite = Suite(
    name="real smoke: hooks, MCP, follow-up, git",
    golden_set=GoldenSet.from_jsonl(HERE / "cases.jsonl"),
    agent=CLIAgent.claude(
        harness=Harness.from_dir(HERE / "harness", name="smoke harness"),
        fixture=HERE / "fixture",
        model="sonnet",
        max_budget_usd=0.25,
        extra_args=["--allowedTools", "Bash(git log:*)", "mcp__shop__shop_motto"],
        git=True,
        timeout=180,
        record_dir=Path(RECORD) / "smoke" if RECORD else None,
    ),
    judge=OutcomeJudge(),
    concurrency=1,
)
