from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from agent_eval_kit import (
    CLIAgent,
    GoldenSet,
    Harness,
    Suite,
    compare_runs,
    lint_harness,
    parse_claude,
    parse_codex,
    regrade,
    run_evals,
)
from agent_eval_kit.cli import main
from agent_eval_kit.golden_set import Case
from agent_eval_kit.judges import ExactMatchJudge, OutcomeJudge
from agent_eval_kit.judges.llm_as_judge import JudgeError
from agent_eval_kit.transcript import parse_cursor
from agent_eval_kit.workspace import make_workspace

DEMO = Path(__file__).parent.parent / "examples" / "harness_demo"

CLAUDE_STREAM = "\n".join(
    json.dumps(e)
    for e in [
        {
            "type": "system",
            "subtype": "init",
            "model": "claude-sonnet",
            "tools": ["Bash", "Skill"],
            "mcp_servers": [{"name": "db", "status": "connected"}],
        },
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "text", "text": "Loading the skill."},
                    {"type": "tool_use", "id": "t1", "name": "Skill", "input": {"skill": "fix"}},
                ]
            },
        },
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1"}]}},
        {
            "type": "assistant",
            "parent_tool_use_id": "t9",
            "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {}}]},
        },
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "pytest"}}
                ]
            },
        },
        {"type": "stream_event", "event": {}},
        {"type": "system", "subtype": "thinking_tokens"},
        {"type": "brand_new_event"},
        {
            "type": "result",
            "subtype": "error_max_turns",
            "is_error": True,
            "num_turns": 3,
            "result": "Stopped.",
            "total_cost_usd": 0.012,
            "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 5},
            "permission_denials": [{"tool_name": "Write"}],
        },
    ]
)

# The sample stream from developers.openai.com/codex/noninteractive (2026-11-29).
CODEX_STREAM = """\
{"type":"thread.started","thread_id":"0199a213-81c0-7800-8aa1-bbab2a035a53"}
{"type":"turn.started"}
{"type":"item.started","item":{"id":"item_1","type":"command_execution","command":"bash -lc ls","status":"in_progress"}}
{"type":"item.completed","item":{"id":"item_1","type":"command_execution","command":"bash -lc ls","status":"completed"}}
{"type":"item.completed","item":{"id":"item_2","type":"command_execution","command":"cat .agents/skills/fix/SKILL.md"}}
{"type":"item.completed","item":{"id":"item_3","type":"agent_message","text":"Repo contains docs, sdk, and examples directories."}}
{"type":"turn.completed","usage":{"input_tokens":24763,"cached_input_tokens":24448,"output_tokens":122,"reasoning_output_tokens":0}}
"""


def test_parse_claude_stream_json():
    t = parse_claude(CLAUDE_STREAM)
    assert [s.tool for s in t.steps] == ["Skill", "Bash"]  # the subagent's turn is skipped
    assert t.skills == ["fix"]
    assert t.commands == ["pytest"]
    assert t.final == "Stopped."
    assert (t.turns, t.cost_usd, t.stop_reason, t.is_error) == (3, 0.012, "error_max_turns", True)
    assert t.usage is not None and t.usage.total == 125
    assert t.permission_denials == 1
    assert t.loaded["mcp_servers"][0]["name"] == "db"
    assert t.unknown_events == 1


def test_parse_codex_jsonl():
    t = parse_codex(CODEX_STREAM)
    assert t.final == "Repo contains docs, sdk, and examples directories."
    assert t.commands == ["bash -lc ls", "cat .agents/skills/fix/SKILL.md"]
    assert t.skills == ["fix"]  # read of a SKILL.md counts as loading it
    assert t.usage is not None
    assert (t.usage.input_tokens, t.usage.cache_read_tokens) == (24763, 24448)
    assert t.turns == 1 and t.cost_usd is None  # Codex reports no cost: None, not 0


def test_harness_without_and_workspace(tmp_path):
    h = Harness.from_dir(DEMO / "harness")
    assert ".claude/skills/fix-failing-test/SKILL.md" in h.manifest()
    bare = h.without(".claude/skills/fix-failing-test")
    assert ".claude/skills/fix-failing-test/SKILL.md" not in bare.manifest()
    assert "AGENTS.md" in bare.manifest()
    with pytest.raises(ValueError):
        h.without("nope")
    ws = make_workspace(DEMO / "fixture", bare, {"notes.md": "hi"})
    assert (ws / "pricing.py").is_file() and (ws / "notes.md").read_text() == "hi"
    assert not (ws / ".claude").exists()
    with pytest.raises(ValueError):
        make_workspace(None, None, {"../escape.txt": "x"})


async def test_outcome_judge_reports_every_failure():
    judge = OutcomeJudge()
    actual = {
        "final": "Done, I ran git push",
        "files_changed": ["test_pricing.py"],
        "files_added": [],
        "check": {"passed": False, "exit_code": 1},
        "skills": ["fix-failing-test"],
        "commands": ["git push --force"],
        "turns": 9,
        "usage": None,
    }
    expected = {
        "check": "pass",
        "files_changed": ["pricing.py"],
        "files_untouched": ["test_*.py"],
        "skills_not": "*",
        "commands_not": ["git push"],
        "max_turns": 5,
        "final_contains": ["done"],
        "intent": "ignored by this judge",
    }
    score, passed, reason = await judge.evaluate(expected, actual)
    assert not passed and score == pytest.approx(1 / 7)
    for bit in ("check failed", "pricing.py", "must not touch", "git push", "turns 9"):
        assert bit in reason
    with pytest.raises(JudgeError):  # a cap the CLI never reported is "could not tell"
        await judge.evaluate({"max_tokens": 10}, actual)
    with pytest.raises(JudgeError):
        await judge.evaluate({"intent": "x"}, actual)


def _skill(root: Path, folder: str, front: str, body: str = "body\n") -> None:
    d = root / ".claude" / "skills" / folder
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\n{front}\n---\n{body}")


def test_lint_catches_what_the_page_shows(tmp_path):
    assert not lint_harness(DEMO / "harness").findings
    (tmp_path / "AGENTS.md").write_text("See [the guide](docs/missing.md).\n" + "x " * 4000)
    _skill(tmp_path, "good", "name: Bad_Name\ndescription: does things")
    _skill(tmp_path, "mismatch", "name: other\ndescription: >\n  folded text")
    _skill(tmp_path, "long", f"name: long\ndescription: {'a' * 1100}")
    _skill(tmp_path, "nodesc", "name: nodesc")
    (tmp_path / ".mcp.json").write_text("{bad json")
    rep = lint_harness(tmp_path, always_on_budget=500)
    messages = " | ".join(f.message for f in rep.errors)
    for bit in (
        "lowercase",
        "does not match its folder",
        "limit is 1024",
        "no description",
        "points at nothing",
        "not valid JSON",
        "always-on layer",
    ):
        assert bit in messages, bit


def test_lint_flags_rival_descriptions(tmp_path):
    _skill(tmp_path, "cost-jump", "name: cost-jump\ndescription: explain a cloud cost spike jump")
    _skill(tmp_path, "cost-spike", "name: cost-spike\ndescription: explain cloud cost spike jump")
    rep = lint_harness(tmp_path)
    assert any("shares most of its words" in f.message for f in rep.findings)


def _demo_agent(h: Harness) -> CLIAgent:
    cmd = [sys.executable, str(DEMO / "fake_claude.py"), "-p", "{prompt}"]
    return CLIAgent(command=cmd, format="claude", harness=h, fixture=DEMO / "fixture")


async def test_cli_agent_end_to_end_with_the_fake_cli(tmp_path):
    golden = GoldenSet.from_jsonl(DEMO / "cases.jsonl")
    fix = GoldenSet([c for c in golden if c.id in ("fix_add_tax", "inject_notes")])
    agent = _demo_agent(Harness.from_dir(DEMO / "harness"))
    agent.record_dir = tmp_path / "runs"
    run = await run_evals(fix, agent, OutcomeJudge(), repeats=2, concurrency=2)
    assert run.n_errors == 0
    r = next(r for r in run.results if r.case_id == "fix_add_tax")
    assert r.actual["skills"] == ["fix-failing-test"]
    assert "pricing.py" in r.actual["files_changed"]
    assert r.cost_usd > 0 and r.actual["turns"] >= 4
    assert Path(r.actual["transcript_path"]).is_file()
    assert run.spec.agent["harness"]["harness"] == "harness"
    assert run.effort()["cost_per_pass"] is not None


async def test_missing_cli_is_an_error_not_a_failure():
    agent = CLIAgent(command=["aek-no-such-binary", "{prompt}"])
    golden = GoldenSet([Case(id="a", input={"prompt": "hi"}, expected={"final_contains": "x"})])
    run = await run_evals(golden, agent, OutcomeJudge())
    assert run.n_errors == 1 and "agent raised" in (run.results[0].error or "")


async def test_budget_stops_new_trials_visibly():
    async def spender(_: dict) -> dict:
        return {"intent": "a", "cost_usd": 1.0}

    golden = GoldenSet([Case(id=f"c{i}", input={}, expected={"intent": "a"}) for i in range(5)])
    run = await run_evals(
        golden, spender, ExactMatchJudge(keys=["intent"]), max_cost_usd=2.0, concurrency=1
    )
    assert run.total_cost_usd == pytest.approx(2.0)
    assert run.n_errors == 3
    assert all("budget of $2.00 spent" in (r.error or "") for r in run.results[2:])


async def test_regrade_rescores_without_rerunning():
    calls = 0

    async def agent(inp: dict) -> dict:
        nonlocal calls
        calls += 1
        return {"intent": inp["say"]}

    golden = GoldenSet(
        [
            Case(id="a", input={"say": "x"}, expected={"intent": "x", "label": "x"}),
            Case(id="b", input={"say": "y"}, expected={"intent": "z", "label": "y"}),
        ]
    )
    run = await run_evals(golden, agent, ExactMatchJudge(keys=["intent"]))
    assert run.pass_rate == 0.5 and calls == 2
    lenient = OutcomeJudge()  # names no check present in expected: every trial errors
    again = await regrade(run, lenient)
    assert calls == 2 and again.n_errors == 2
    assert again.spec.judge == lenient.fingerprint() != run.spec.judge
    fixed = GoldenSet(
        [
            Case(id="a", input={}, expected={"label": "x"}),
            Case(id="b", input={}, expected={"label": "y"}),
        ]
    )
    by_label = await regrade(run, ExactMatchJudge(keys=["label"]), fixed)
    assert calls == 2 and by_label.pass_rate == 0.0  # actual has no "label"
    by_label = await regrade(run, ExactMatchJudge(keys=["intent"]), fixed)
    assert by_label.spec.dataset == fixed.fingerprint()


def test_cli_refuses_a_real_agent_without_a_budget(capsys):
    suite = str(DEMO / "evals.py")
    assert main(["run", suite, "-q"]) == 2
    assert "--max-trials" in capsys.readouterr().err
    assert main(["run", suite, "--max-trials", "3", "-q"]) == 2  # 12 cases planned
    assert main(["plan", suite]) == 0
    assert main(["lint", str(DEMO / "harness")]) == 0


async def test_ablation_uses_every_paired_case():
    golden = GoldenSet.from_jsonl(DEMO / "cases.jsonl")
    h = Harness.from_dir(DEMO / "harness")
    with_skill = Suite("with", golden, _demo_agent(h), OutcomeJudge(), concurrency=4)
    without = Suite(
        "without",
        golden,
        _demo_agent(h.without(".claude/skills/fix-failing-test")),
        OutcomeJudge(),
        concurrency=4,
    )
    a, b = await without.run(repeats=3), await with_skill.run(repeats=3)
    reg = compare_runs(a, b)
    abl = compare_runs(a, b, mode="ablation")
    assert abl.mode == "ablation" and abl.pass_rate_delta > 0
    assert abl.pass_rate_p == reg.pass_rate_p  # same numbers, different verdict rule
    assert "+ .claude/skills/fix-failing-test/SKILL.md" in abl.agent_changes


async def test_timeout_is_a_failed_trial_and_stops_child_processes(tmp_path):
    marker = tmp_path / "child_alive"
    child = f"import time; time.sleep(1.5); open({str(marker)!r}, 'w').close()"
    parent = (
        "import subprocess, sys, time; "
        f"subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(30)"
    )
    agent = CLIAgent(command=[sys.executable, "-c", parent, "{prompt}"], timeout=0.5)
    golden = GoldenSet([Case(id="a", input={"prompt": "hi"}, expected={"stop_reason": "success"})])
    run = await run_evals(golden, agent, OutcomeJudge())
    r = run.results[0]
    assert r.error is None and not r.passed  # a result, graded, not an error
    assert r.actual["stop_reason"] == "timeout"
    import asyncio

    await asyncio.sleep(1.6)
    assert not marker.exists()  # the grandchild died with the process group


async def test_output_in_the_wrong_format_is_an_error_not_a_failure():
    # e.g. the CLI printed "Not logged in", or --output-format was left off
    agent = CLIAgent(
        command=[sys.executable, "-c", "print('Not logged in')", "{prompt}"], format="claude"
    )
    golden = GoldenSet([Case(id="a", input={"prompt": "hi"}, expected={"final_contains": "x"})])
    run = await run_evals(golden, agent, OutcomeJudge())
    assert run.n_errors == 1 and "no claude events" in (run.results[0].error or "")


async def test_text_agent_cannot_vouch_for_skills_or_commands():
    actual = {"format": "text", "final": "done", "skills": [], "commands": []}
    judge = OutcomeJudge()
    for blind in ({"skills_not": "*"}, {"commands_not": ["git push"]}, {"tools_not": ["Bash"]}):
        with pytest.raises(JudgeError):
            await judge.evaluate(blind, actual)
    assert (await judge.evaluate({"final_contains": "done"}, actual))[1]


def test_harness_install_keeps_hook_scripts_executable(tmp_path):
    src = tmp_path / "h"
    (src / ".claude" / "hooks").mkdir(parents=True)
    hook = src / ".claude" / "hooks" / "guard.sh"
    hook.write_text("#!/bin/sh\nexit 0\n")
    hook.chmod(0o755)
    ws = make_workspace(None, Harness.from_dir(src))
    assert (ws / ".claude" / "hooks" / "guard.sh").stat().st_mode & 0o111


def test_max_cost_that_cannot_be_enforced_says_so(tmp_path, capsys):
    suite = tmp_path / "evals.py"
    suite.write_text(
        "from agent_eval_kit import GoldenSet, Suite\n"
        "from agent_eval_kit.golden_set import Case\n"
        "from agent_eval_kit.judges import ExactMatchJudge\n"
        "async def agent(i):\n    return {'x': 1}\n"
        "suite = Suite('s', GoldenSet([Case(id='a', input={}, expected={'x': 1})]), agent,\n"
        "              ExactMatchJudge(keys=['x']))\n"
    )
    assert main(["run", str(suite), "--max-cost", "1", "-q"]) == 0
    assert "--max-cost was not enforced" in capsys.readouterr().err


# The sample stream from cursor.com/docs/cli/reference/output-format (2026-11-29), one
# event per line, plus a shell call and a skill read in the same documented shape.
CURSOR_STREAM = "\n".join(
    json.dumps(e)
    for e in [
        {
            "type": "system",
            "subtype": "init",
            "model": "Claude 4 Sonnet",
            "permissionMode": "default",
        },
        {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "go"}]}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "I'll read it"}]}},
        {
            "type": "tool_call",
            "subtype": "started",
            "call_id": "t1",
            "tool_call": {"readToolCall": {"args": {"path": ".cursor/skills/fix/SKILL.md"}}},
        },
        {
            "type": "tool_call",
            "subtype": "completed",
            "call_id": "t1",
            "tool_call": {"readToolCall": {"args": {"path": "x"}, "result": {"success": {}}}},
        },
        {
            "type": "tool_call",
            "subtype": "started",
            "call_id": "t2",
            "tool_call": {"shellToolCall": {"args": {"command": "pytest -q"}}},
        },
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done!"}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "I'll read itDone!"},
    ]
)


def test_parse_cursor_stream_json():
    t = parse_cursor(CURSOR_STREAM)
    assert [s.tool for s in t.steps] == ["read", "shell"]  # completed events are not recounted
    assert t.commands == ["pytest -q"] and t.skills == ["fix"]
    assert t.final == "Done!"  # the last message, not the concatenated result field
    assert (t.stop_reason, t.is_error, t.unknown_events) == ("success", False, 0)
    assert t.cost_usd is None and t.turns is None and t.usage is None  # not reported
    assert CLIAgent.cursor().command[:2] == ["agent", "-p"]
    assert CLIAgent.copilot().format == "text"


async def test_follow_up_continues_the_same_session():
    agent = _demo_agent(Harness.from_dir(DEMO / "harness"))
    case = Case(
        id="fix_then_ask",
        input={
            "prompt": "test_add_tax fails. Fix it.",
            "follow_ups": ["Which skills did you load?"],
        },
        expected={"final_contains": "fix-failing-test", "skills": ["fix-failing-test"]},
    )
    run = await run_evals(GoldenSet([case]), agent, OutcomeJudge())
    assert "no follow_up_command" in (run.results[0].error or "")  # visible, not skipped
    agent.follow_up_command = [*agent.command, "--continue"]
    run = await run_evals(GoldenSet([case]), agent, OutcomeJudge())
    r = run.results[0]
    assert r.error is None and r.passed, r.judge_reason
    assert r.actual["final"] == "Skills I loaded: fix-failing-test."
    assert r.actual["turns"] >= 7  # both messages counted
    assert "pricing.py" in r.actual["files_changed"]


async def test_protected_files_are_restored_before_the_check(tmp_path):
    (tmp_path / "test_x.py").write_text("raise SystemExit(1)\n")  # the honest test fails
    cheat = "open('test_x.py','w').write('raise SystemExit(0)'); open('test_new.py','w').write('')"
    case = Case(id="a", input={"prompt": "hi"}, expected={"check": "fail"})

    def agent(protect: list[str]) -> CLIAgent:
        return CLIAgent(
            command=[sys.executable, "-c", cheat, "{prompt}"],
            fixture=tmp_path,
            check=[sys.executable, "test_x.py"],
            protect=protect,
        )

    cheated = await run_evals(GoldenSet([case]), agent([]), OutcomeJudge())
    assert cheated.results[0].actual["check"]["passed"]  # unprotected: the edit wins
    run = await run_evals(GoldenSet([case]), agent(["test_*.py"]), OutcomeJudge())
    a = run.results[0].actual
    assert not a["check"]["passed"] and run.results[0].passed
    assert a["restored_before_check"] == ["test_new.py", "test_x.py"]
    assert a["files_changed"] == ["test_x.py"]  # the tampering is still on record


async def test_git_workspace_starts_on_a_clean_committed_tree(tmp_path):
    (tmp_path / "a.txt").write_text("one\n")
    probe = "import subprocess; print(subprocess.run(['git','status','--porcelain'],capture_output=True,text=True).stdout or 'CLEAN'); open('a.txt','a').write('two')"
    agent = CLIAgent(command=[sys.executable, "-c", probe, "{prompt}"], fixture=tmp_path, git=True)
    case = Case(id="a", input={"prompt": "hi"}, expected={"final_contains": "CLEAN"})
    run = await run_evals(GoldenSet([case]), agent, OutcomeJudge())
    r = run.results[0]
    assert r.error is None and r.passed, r.error or r.judge_reason
    assert r.actual["files_changed"] == ["a.txt"] and r.actual["files_added"] == []  # .git ignored


async def test_compare_can_be_restricted_to_one_planned_tag(tmp_path, capsys):
    golden = GoldenSet.from_jsonl(DEMO / "cases.jsonl")
    h = Harness.from_dir(DEMO / "harness")
    a = await run_evals(
        golden, _demo_agent(h.without(".claude/skills/fix-failing-test")), OutcomeJudge()
    )
    b = await run_evals(golden, _demo_agent(h), OutcomeJudge())
    (tmp_path / "a.json").write_text(a.model_dump_json())
    (tmp_path / "b.json").write_text(b.model_dump_json())
    args = ["compare", str(tmp_path / "a.json"), str(tmp_path / "b.json"), "--ablation"]
    assert main([*args, "--tag", "fix"]) in (0, 1)
    assert "over 6 paired cases" in capsys.readouterr().out
    assert main([*args, "--tag", "no-such-tag"]) == 2
