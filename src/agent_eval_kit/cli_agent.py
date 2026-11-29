"""Run a real agent CLI, headless, in a fresh workspace, as an eval agent.

:class:`CLIAgent` is an ordinary agent function (``async (dict) -> dict``), so
everything else in the kit (repeats, judges, comparison, calibration) works on
it unchanged. Per trial it:

1. copies the fixture repo into a new temporary folder and lays the harness
   (contract, skills, settings, ``.mcp.json``) over it,
2. runs the CLI once with the case prompt and a timeout,
3. parses its event stream into a :class:`~agent_eval_kit.transcript.Transcript`,
4. diffs the workspace and, if asked, runs a check command there (your tests),
5. returns all of it as the trial's ``actual``, then deletes the folder.

A CLI that never ran (not installed, not signed in, empty output with a
non-zero exit) raises, so the trial is an *error*, kept out of the pass rate.
A CLI that ran and did the wrong thing, hit its turn cap or looped until the
timeout is a *result*: it fails its checks like any other wrong answer.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import time
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

from .cost_tracker import current_case
from .transcript import PARSERS, Format
from .workspace import Harness, changes, make_workspace, snapshot

_TAIL = 4_000


@dataclass
class CLIAgent:
    """An agent CLI under test.

    Args:
        command: argv with a ``{prompt}`` placeholder, e.g.
            ``["claude", "-p", "{prompt}", "--output-format", "stream-json", "--verbose"]``.
        format: How to parse stdout: ``claude``, ``codex`` or ``text``.
        harness: Files laid over the workspace (contract, skills, settings).
        fixture: A folder copied into every workspace first.
        check: A command run in the workspace after the agent, such as your
            tests. Its exit code lands in ``actual["check"]``.
        timeout: Seconds before the agent is stopped. A stopped agent is a
            failed trial (``stop_reason == "timeout"``), not an error.
        env: Extra environment variables for the CLI.
        record_dir: If set, raw stdout, stderr and a record of every trial are
            kept here, so the run can be read or re-parsed later.
        follow_up_command: argv that sends one more message to the same
            session (``{prompt}`` placeholder). Needed for cases with
            ``input.follow_ups``; the presets set it.
        protect: Globs of files (your tests) put back to their pre-agent
            content before the check runs, so a check cannot be passed by
            editing them. The tampering still shows in the diff. A case can
            override it with ``input.protect``.
        git: Make the workspace a git repository with one baseline commit
            before the agent starts, for tasks that need ``git diff`` or
            history.
        name: Shown in reports. Defaults to the executable and harness name.
    """

    command: list[str]
    format: Format = "text"
    harness: Harness | None = None
    fixture: str | Path | None = None
    check: list[str] | None = None
    timeout: float = 600.0
    env: dict[str, str] = field(default_factory=dict)
    record_dir: str | Path | None = None
    name: str = ""
    follow_up_command: list[str] | None = None
    protect: list[str] = field(default_factory=list)
    git: bool = False

    def __post_init__(self) -> None:
        if not any("{prompt}" in part for part in self.command):
            raise ValueError("command needs a {prompt} placeholder")
        if self.format not in PARSERS:
            raise ValueError(f"unknown format {self.format!r}; use one of {sorted(PARSERS)}")

    @classmethod
    def claude(
        cls,
        *,
        max_budget_usd: float | None = None,
        max_turns: int | None = None,
        model: str | None = None,
        permission_mode: str = "acceptEdits",
        isolate_user_config: bool = True,
        extra_args: list[str] | None = None,
        **kwargs: Any,
    ) -> CLIAgent:
        """Claude Code in print mode, emitting stream-json.

        Project files in the workspace (``CLAUDE.md``, ``.claude/skills``,
        ``.claude/settings.json`` hooks, ``.mcp.json``) are read in ``-p`` mode
        per the Claude Code docs. A real run (2026-11-29) confirmed the contract
        and skills load; hooks and project MCP servers have not been exercised
        here, so check ``loaded`` for the MCP servers a session started. With
        ``isolate_user_config`` the session loads project and local settings
        only (``--setting-sources project,local``), so an engineer's personal
        skills and settings stay out of the eval (checked 2026-11-29); Claude
        Code's built-in skills still load. Read ``loaded`` in the report for
        what the session actually started with. Permission prompts are denied
        (``--permission-prompts none``), so a trial never hangs on one.

        Flags checked against ``claude --help`` 2.1.316. ``--max-turns`` is not
        listed there; pass ``max_turns`` only after checking your version.
        """
        cmd = ["claude", "-p", "{prompt}", "--output-format", "stream-json", "--verbose"]
        cmd += ["--permission-mode", permission_mode, "--permission-prompts", "none"]
        if isolate_user_config:
            cmd += ["--setting-sources", "project,local"]
        if max_budget_usd is not None:
            cmd += ["--max-budget-usd", str(max_budget_usd)]
        if max_turns is not None:
            cmd += ["--max-turns", str(max_turns)]
        if model:
            cmd += ["--model", model]
        cmd += list(extra_args or [])
        kwargs.setdefault("follow_up_command", [*cmd, "--continue"])
        return cls(command=cmd, format="claude", **kwargs)

    @classmethod
    def codex(
        cls,
        *,
        model: str | None = None,
        sandbox: str = "workspace-write",
        isolate_user_config: bool = True,
        ephemeral: bool = True,
        extra_args: list[str] | None = None,
        **kwargs: Any,
    ) -> CLIAgent:
        """OpenAI Codex CLI, ``codex exec --json``.

        Cases with follow-up messages need ``ephemeral=False``: a follow-up is
        sent with ``codex exec resume --last``, which needs the session on disk.


        The workspace is a fresh temporary folder: not a git repository (hence
        ``--skip-git-repo-check``) and not a trusted project, so Codex reads
        ``AGENTS.md`` but does not load project config or project MCP servers.
        ``--ephemeral`` keeps session files off disk; ``--ignore-user-config``
        skips ``$CODEX_HOME/config.toml``. Flags from
        developers.openai.com/codex/noninteractive, read 2026-11-29. This
        preset has not been run against a real Codex install: the parser is
        tested on the documented sample stream only.
        """
        cmd = ["codex", "exec", "--json", "--skip-git-repo-check", "--sandbox", sandbox]
        if ephemeral:
            cmd.append("--ephemeral")
        if isolate_user_config:
            cmd.append("--ignore-user-config")
        if model:
            cmd += ["--model", model]
        cmd += list(extra_args or [])
        if not ephemeral:
            kwargs.setdefault("follow_up_command", [*cmd, "resume", "--last", "{prompt}"])
        return cls(command=[*cmd, "{prompt}"], format="codex", **kwargs)

    @classmethod
    def cursor(
        cls,
        *,
        model: str | None = None,
        force: bool = False,
        extra_args: list[str] | None = None,
        **kwargs: Any,
    ) -> CLIAgent:
        """Cursor CLI, ``agent -p --output-format stream-json``.

        ``--trust`` accepts the fresh workspace without a prompt. ``force``
        adds ``--force``, which lets the agent run commands unless denied; leave
        it off unless the trial runs somewhere you can afford that. The stream
        reports no cost, tokens or turns, so those caps cannot be checked and
        ``--max-cost`` cannot count Cursor trials. Flags and event format from
        cursor.com/docs/cli (read 2026-11-29). Not run against a real Cursor
        install: the parser is tested on the documented sample stream only.
        """
        cmd = ["agent", "-p", "{prompt}", "--output-format", "stream-json", "--trust"]
        if force:
            cmd.append("--force")
        if model:
            cmd += ["--model", model]
        cmd += list(extra_args or [])
        kwargs.setdefault("follow_up_command", [*cmd, "--continue"])
        return cls(command=cmd, format="cursor", **kwargs)

    @classmethod
    def copilot(
        cls, *, model: str | None = None, extra_args: list[str] | None = None, **kwargs: Any
    ) -> CLIAgent:
        """GitHub Copilot CLI, ``copilot -p``, graded as plain text.

        GitHub documents ``--output-format=json`` but not its event schema, so
        there is no parser: a Copilot trial is graded on its reply, the
        workspace diff and the check command, and skill, command and tool
        checks raise instead of passing. Grant tools with ``extra_args``
        (``--allow-tool=...``). Flags from docs.github.com (read 2026-11-29);
        not run against a real install.
        """
        cmd = ["copilot", "-p", "{prompt}", "-s", "--no-ask-user"]
        if model:
            cmd.append(f"--model={model}")
        cmd += list(extra_args or [])
        kwargs.setdefault("follow_up_command", [*cmd, "--continue"])
        return cls(command=cmd, format="text", **kwargs)

    def describe(self) -> dict[str, Any]:
        """Everything that defines this agent, for the run spec and comparisons."""
        return {
            "agent": self.name or Path(self.command[0]).name,
            "command": self.command,
            "format": self.format,
            "harness": self.harness.describe() if self.harness else None,
            "fixture": _tree_hash(Path(self.fixture)) if self.fixture else None,
            "check": self.check,
            "timeout": self.timeout,
            "protect": self.protect,
            "git": self.git,
        }

    async def __call__(self, case_input: dict[str, Any]) -> dict[str, Any]:
        prompt = case_input.get("prompt")
        if not isinstance(prompt, str) or not prompt:
            raise ValueError("a CLIAgent case needs input.prompt")
        workspace = make_workspace(
            case_input.get("fixture", self.fixture), self.harness, case_input.get("files")
        )
        try:
            if self.git:
                await _git_baseline(workspace)
            return await self._run(case_input, prompt, workspace)
        finally:
            shutil.rmtree(workspace, ignore_errors=True)

    async def _run(
        self, case_input: dict[str, Any], prompt: str, workspace: Path
    ) -> dict[str, Any]:
        key = current_case() or "adhoc"
        argv = [part.replace("{prompt}", prompt) for part in self.command]
        argv += [str(a) for a in case_input.get("args", [])]
        env = {
            **os.environ,
            **self.env,
            "AEK_CASE": key.rsplit("#", 1)[0],
            "AEK_TRIAL": key.rsplit("#", 1)[-1],
        }
        before = snapshot(workspace)
        t0 = time.perf_counter()
        stdout, stderr, code, timed_out = await _exec(argv, workspace, env, self.timeout)
        seconds = time.perf_counter() - t0
        if not stdout.strip() and code not in (0, None) and not timed_out:
            raise RuntimeError(
                f"{argv[0]} exited {code} with no output: {stderr.strip()[-300:] or 'no stderr'}"
            )
        transcript = PARSERS[self.format](stdout)
        follow_ups = case_input.get("follow_ups") or []
        if follow_ups and not self.follow_up_command:
            raise ValueError("the case has follow_ups but the agent has no follow_up_command")
        for message in follow_ups:
            if timed_out:
                break
            more = [p.replace("{prompt}", str(message)) for p in self.follow_up_command or []]
            out2, err2, code, timed_out = await _exec(more, workspace, env, self.timeout)
            stdout += f"\n{out2}"
            stderr += err2
            transcript = transcript.merge(PARSERS[self.format](out2))
        seconds = time.perf_counter() - t0
        if self.format != "text" and transcript.events == 0 and not timed_out:
            # Not a failed answer: the eval is misconfigured or the CLI printed
            # an error (not signed in, missing --output-format flag).
            raise RuntimeError(
                f"{argv[0]} printed no {self.format} events (exit {code}): "
                f"{(stdout.strip() or stderr.strip())[-300:]}"
            )
        if timed_out:
            transcript.stop_reason = "timeout"
        after = snapshot(workspace)
        diff = changes(before, after)
        restored = _restore(workspace, before, after, case_input.get("protect", self.protect))

        check = case_input.get("check", self.check)
        check_result = None
        if check:
            out, err, ccode, ctimed = await _exec(list(check), workspace, env, self.timeout)
            check_result = {
                "exit_code": -1 if ctimed else ccode,
                "passed": ccode == 0 and not ctimed,
                "output": (out + err)[-_TAIL:],
            }

        actual: dict[str, Any] = {
            "format": self.format,
            "final": transcript.final,
            "trajectory": [s.model_dump() for s in transcript.steps],
            "skills": transcript.skills,
            "commands": transcript.commands,
            "loaded": transcript.loaded,
            **diff,
            "restored_before_check": restored,
            "check": check_result,
            "usage": transcript.usage.model_dump() if transcript.usage else None,
            "cost_usd": transcript.cost_usd,
            "turns": transcript.turns,
            "stop_reason": transcript.stop_reason,
            "is_error": transcript.is_error,
            "permission_denials": transcript.permission_denials,
            "exit_code": code,
            "seconds": round(seconds, 2),
            "stderr": stderr[-_TAIL:],
        }
        if self.record_dir:
            folder = Path(self.record_dir) / re.sub(r"[^\w.#-]", "_", key)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "stdout.jsonl").write_text(stdout)
            (folder / "stderr.txt").write_text(stderr)
            (folder / "record.json").write_text(json.dumps(actual, indent=2, default=str))
            actual["transcript_path"] = str(folder / "stdout.jsonl")
        return actual


async def _exec(
    argv: list[str], cwd: Path, env: dict[str, str], timeout: float
) -> tuple[str, str, int | None, bool]:
    """Run a command. Return stdout, stderr, exit code and whether it timed out."""
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,  # own process group, so a timeout stops its children too
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGKILL)
        out, err = await proc.communicate()
        return out.decode(errors="replace"), err.decode(errors="replace"), None, True
    return out.decode(errors="replace"), err.decode(errors="replace"), proc.returncode, False


def _restore(
    workspace: Path, before: dict[str, bytes], after: dict[str, bytes], globs: list[str]
) -> list[str]:
    """Put protected files back as they were before the agent. Return those touched."""
    touched = []
    for rel in sorted(set(before) | set(after)):
        if not any(fnmatch(rel, g) for g in globs) or before.get(rel) == after.get(rel):
            continue
        target = workspace / rel
        if rel in before:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(before[rel])
        else:
            target.unlink(missing_ok=True)
        touched.append(rel)
    return touched


async def _git_baseline(workspace: Path) -> None:
    """``git init`` and one commit of everything, so the agent starts on a clean tree."""
    ident = ["-c", "user.name=aek", "-c", "user.email=aek@localhost", "-c", "commit.gpgsign=false"]
    for argv in (
        ["git", "init", "-q"],
        ["git", "add", "-A"],
        ["git", *ident, "commit", "-q", "--allow-empty", "-m", "baseline"],
    ):
        _, err, code, _ = await _exec(argv, workspace, dict(os.environ), 60)
        if code != 0:
            raise RuntimeError(
                f"{' '.join(argv[:2])} failed in the workspace: {err.strip()[-200:]}"
            )


def _tree_hash(folder: Path) -> str:
    h = hashlib.sha256()
    for rel, data in snapshot(folder).items():
        h.update(rel.encode())
        h.update(hashlib.sha256(data).digest())
    return h.hexdigest()[:12]
