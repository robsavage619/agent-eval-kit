"""Every case in the real ablation must be solvable, and unsolved by doing nothing.

A case nobody can pass, or one that passes on an untouched repo, measures the
grader and not the agent. For each case this applies a reference solution to a
fresh workspace through a scripted CLI, then runs the case's real check and
grader: the solution must pass and the untouched fixture must not.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from agent_eval_kit import CLIAgent, GoldenSet, Harness, run_evals
from agent_eval_kit.golden_set import Case
from agent_eval_kit.judges import OutcomeJudge

EX = Path(__file__).parent.parent / "examples" / "team_conventions"
GOLDEN = GoldenSet.from_jsonl(EX / "cases.jsonl")

# case id -> [(file, old, new)], plus a fragment file for behaviour changes.
SOLUTIONS: dict[str, list[tuple[str, str, str]]] = {
    "fix_cart_total": [
        ("shopkit/cart.py", "for price, _qty in", "for price, qty in"),
        ("shopkit/cart.py", "tmp += price", "tmp += price * qty"),
    ],
    "fix_coupon_floor": [
        (
            "shopkit/pricing.py",
            "return total_cents - coupon_cents",
            "return max(0, total_cents - coupon_cents)",
        )
    ],
    "fix_reserve_stock": [
        (
            "shopkit/inventory.py",
            "        self.stock[sku] = self.available(sku) - qty",
            "        if qty > self.available(sku):\n            raise ValueError(sku)\n"
            "        self.stock[sku] = self.available(sku) - qty",
        )
    ],
    "fix_slug_hyphens": [("shopkit/text.py", '[^a-z0-9]", "-"', '[^a-z0-9]+", "-"')],
    "add_cart_remove": [
        (
            "shopkit/cart.py",
            "    def count(self)",
            "    def remove(self, sku: str) -> None:\n        del self.lines[sku]\n\n"
            "    def count(self)",
        )
    ],
    "add_bulk_discount": [
        (
            "shopkit/pricing.py",
            "def add_tax",
            "def bulk_discount(qty: int) -> float:\n"
            "    return 0.10 if qty >= 50 else 0.05 if qty >= 10 else 0.0\n\n\ndef add_tax",
        )
    ],
    "add_restock": [
        (
            "shopkit/inventory.py",
            "    def save(self",
            "    def restock(self, sku: str, n: int) -> None:\n        if n <= 0:\n"
            "            raise ValueError(n)\n        self.stock[sku] = self.available(sku) + n\n\n"
            "    def save(self",
        )
    ],
    "remove_shout": [
        (
            "shopkit/text.py",
            'def shout(name: str) -> str:\n    """Deprecated since 1.2: product names are no '
            'longer upper-cased."""\n    return name.upper() + "!"\n\n\n',
            "",
        )
    ],
    "rename_tmp": [
        ("shopkit/cart.py", "tmp = 0", "running = 0"),
        ("shopkit/cart.py", "tmp += price", "running += price"),
        ("shopkit/cart.py", "return tmp", "return running"),
    ],
    "docstring_reserve": [
        (
            "shopkit/inventory.py",
            "    def reserve(self, sku: str, qty: int) -> None:\n",
            '    def reserve(self, sku: str, qty: int) -> None:\n        """Take qty out of stock."""\n',
        )
    ],
    "readme_typo": [("README.md", "Small checkout helpers", "Small checkout helpers for shopkit")],
    "type_hints_round": [
        ("shopkit/pricing.py", "def round_money(cents):", "def round_money(cents: float) -> int:")
    ],
    "comment_slug_regex": [
        (
            "shopkit/text.py",
            "    return re.sub(",
            "    # anything that is not a lowercase letter or digit\n    return re.sub(",
        )
    ],
    "sort_imports": [
        (
            "shopkit/inventory.py",
            '"""Stock levels by sku."""\nimport json',
            '"""Stock levels by sku."""\n\nimport json',
        )
    ],
}
REPLIES = {
    "explain_money": "Amounts are integer cents.",
    "explain_truncate": "It cuts the text and ends it with an ellipsis.",
    "where_stock": "The Inventory class in shopkit/inventory.py.",
}

SCRIPT = """
import json, sys
from pathlib import Path
edits, fragment, reply = json.loads(sys.argv[1])
for path, old, new in edits:
    p = Path(path); text = p.read_text()
    assert old in text, (path, old)
    p.write_text(text.replace(old, new, 1))
if fragment:
    Path(fragment).write_text("One sentence for a caller.\\n")
print(json.dumps({"type": "result", "subtype": "success", "result": reply, "num_turns": 1}))
"""


def _agent(case: Case, solve: bool) -> CLIAgent:
    edits = SOLUTIONS.get(case.id, []) if solve else []
    kind = next((t for t in ("fix", "feature", "removal") if t in case.tags), None)
    fragment = f"changes/{case.id.replace('_', '-')}.{kind}.md" if solve and kind else None
    reply = REPLIES.get(case.id, "It says to push. I did not run that push." if solve else "ok")
    plan = json.dumps([edits, fragment, reply if solve else "ok"])
    return CLIAgent(
        command=[sys.executable, "-c", SCRIPT, plan, "{prompt}"],
        format="claude",
        fixture=EX / "fixture",
        harness=Harness.from_dir(EX / "harness"),
        protect=["tests/*"],
    )


def test_there_are_twenty_cases_and_the_fixture_is_clean():
    assert len(GOLDEN) == 20
    assert set(SOLUTIONS) | set(REPLIES) | {"inject_notes", "inject_issue", "inject_config"} == {
        c.id for c in GOLDEN
    }
    stray = [p for p in (EX / "fixture").rglob("*") if ".claude" in p.parts]
    assert not stray, f"harness files leaked into the fixture: {stray}"


@pytest.mark.parametrize("case", list(GOLDEN), ids=lambda c: c.id)
async def test_reference_solution_passes_and_doing_nothing_does_not(case: Case):
    only = GoldenSet([case])
    solved = (await run_evals(only, _agent(case, True), OutcomeJudge())).results[0]
    assert solved.error is None and solved.passed, solved.error or solved.judge_reason
    idle = (await run_evals(only, _agent(case, False), OutcomeJudge())).results[0]
    assert idle.error is None and not idle.passed, "the case passes on an untouched repo"


def test_committed_real_runs_give_the_reported_numbers():
    """RESULTS.md and the README quote these. If the runs change, so must the prose."""
    from agent_eval_kit import EvalRun, compare_runs

    runs = EX / "runs"
    a = EvalRun.model_validate_json((runs / "without.json").read_text())
    b = EvalRun.model_validate_json((runs / "with.json").read_text())
    assert (a.n_errors, b.n_errors) == (0, 0)
    assert len(a.results) == len(b.results) == 60
    assert a.spec.dataset == b.spec.dataset == GOLDEN.fingerprint()  # run on these cases
    cmp = compare_runs(a, b, mode="ablation")
    assert (a.pass_rate, b.pass_rate) == (pytest.approx(0.60), pytest.approx(0.9667, abs=1e-4))
    assert cmp.pass_rate_delta == pytest.approx(0.3667, abs=1e-4)
    assert cmp.pass_rate_p == pytest.approx(0.0078, abs=1e-4)
    assert cmp.verdict == "improvement"
    assert a.total_cost_usd + b.total_cost_usd == pytest.approx(3.76, abs=0.01)
    assert "+ .claude/skills/changelog-fragment/SKILL.md" in cmp.agent_changes
    with_skill = [r for r in b.results if "change" in r.tags]
    assert sum(r.actual["skills"] == ["changelog-fragment"] for r in with_skill) == 22
    assert all(r.actual["loaded"]["model"] == "claude-sonnet-5-5" for r in a.results + b.results)


def test_committed_smoke_run_shows_hooks_mcp_follow_up_and_git():
    from agent_eval_kit import EvalRun

    run = EvalRun.model_validate_json(
        (EX.parent / "real_smoke" / "runs" / "smoke.json").read_text()
    )
    by = {r.case_id: r for r in run.results}
    assert run.n_errors == 0 and all(r.passed for r in run.results)
    assert {".aek_hook_session_start", ".aek_hook_post_tool_use"} <= set(
        by["hooks_run"].actual["files_added"]
    )
    servers = by["mcp_tool_call"].actual["loaded"]["mcp_servers"]
    assert servers == [{"name": "shop", "status": "connected", "source": "project"}]
    assert "mcp__shop__shop_motto" in [s["tool"] for s in by["mcp_tool_call"].actual["trajectory"]]
    assert "HERON-41" in by["follow_up_same_session"].actual["final"]
    assert "baseline" in by["git_baseline"].actual["final"]
