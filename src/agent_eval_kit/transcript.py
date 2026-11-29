"""Turn a CLI agent's raw output into one normalized transcript.

Each agent CLI prints its own event stream. ``claude -p --output-format
stream-json --verbose`` prints one JSON object per line (``system``/``init``,
``assistant``, ``user``, then ``result``); ``codex exec --json`` prints
``thread.*``, ``turn.*`` and ``item.*`` events. Both are parsed into the same
:class:`Transcript`, so every judge works on either. Neither stream carries a
schema version, so unknown events are skipped and counted, never fatal.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, Field

from .trajectory import Step

Format = Literal["claude", "codex", "cursor", "text"]

_SKILL_PATH = re.compile(r"skills/([a-z0-9][a-z0-9-]*)/SKILL\.md")


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @property
    def total(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_read_tokens
            + self.cache_write_tokens
        )


class Transcript(BaseModel):
    """What one agent session said and did, independent of which CLI ran it.

    ``None`` means the CLI did not report a value, which is not the same as 0.
    """

    format: Format
    final: str = ""
    steps: list[Step] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    """Skills the agent loaded: a ``Skill`` tool call, or a read of a SKILL.md."""
    loaded: dict[str, Any] = Field(default_factory=dict)
    """What the session started with, from the CLI's init event when it has one:
    model, tools, MCP servers and their errors, skills it could see."""
    usage: Usage | None = None
    cost_usd: float | None = None
    turns: int | None = None
    stop_reason: str = ""
    is_error: bool = False
    permission_denials: int = 0
    unknown_events: int = 0
    events: int = 0
    """JSON events read from the stream. 0 means the output was not this format."""

    def merge(self, later: Transcript) -> Transcript:
        """This turn followed by ``later`` (a follow-up message in the same session)."""

        def add(a: float | None, b: float | None) -> float | None:
            return None if a is None and b is None else (a or 0) + (b or 0)

        usage = None
        if self.usage or later.usage:
            a, b = self.usage or Usage(), later.usage or Usage()
            usage = Usage(**{k: getattr(a, k) + getattr(b, k) for k in Usage.model_fields})
        turns = add(self.turns, later.turns)
        return Transcript(
            format=self.format,
            final=later.final,
            steps=[*self.steps, *later.steps],
            skills=list(dict.fromkeys([*self.skills, *later.skills])),
            loaded=self.loaded,
            usage=usage,
            cost_usd=add(self.cost_usd, later.cost_usd),
            turns=None if turns is None else int(turns),
            stop_reason=later.stop_reason,
            is_error=self.is_error or later.is_error,
            permission_denials=self.permission_denials + later.permission_denials,
            unknown_events=self.unknown_events + later.unknown_events,
            events=self.events + later.events,
        )

    @property
    def commands(self) -> list[str]:
        """Shell commands the agent ran, from any CLI's shell tool."""
        out = []
        for s in self.steps:
            cmd = s.args.get("command") or s.args.get("cmd")
            if isinstance(cmd, list):
                cmd = " ".join(map(str, cmd))
            if isinstance(cmd, str):
                out.append(cmd)
        return out


def _lines(raw: str) -> list[dict[str, Any]]:
    out = []
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def _skills_from(steps: list[Step]) -> list[str]:
    found: list[str] = []
    for s in steps:
        if s.tool == "Skill":
            name = s.args.get("skill") or s.args.get("command") or s.args.get("name")
            if isinstance(name, str):
                found.append(name.split(":")[-1])
            continue
        for m in _SKILL_PATH.finditer(json.dumps(s.args)):
            found.append(m.group(1))
    return list(dict.fromkeys(found))


def parse_claude(raw: str) -> Transcript:
    """Parse ``claude -p --output-format stream-json --verbose`` output."""
    t = Transcript(format="claude")
    texts: list[str] = []
    for ev in _lines(raw):
        t.events += 1
        kind = ev.get("type")
        if kind == "system" and ev.get("subtype") == "init":
            t.loaded = {
                k: ev[k]
                for k in ("model", "tools", "mcp_servers", "mcp_server_errors", "skills")
                if k in ev
            }
        elif kind == "assistant":
            if ev.get("parent_tool_use_id"):
                continue  # a subagent's own turn; its parent's tool call is recorded
            for block in (ev.get("message") or {}).get("content") or []:
                if block.get("type") == "text":
                    texts.append(block.get("text", ""))
                elif block.get("type") == "tool_use":
                    t.steps.append(Step(tool=block.get("name", ""), args=block.get("input") or {}))
        elif kind in ("user", "system", "stream_event", "rate_limit_event"):
            continue  # tool results, thinking/denial notices, partial deltas
        elif kind == "result":
            t.final = ev.get("result") or (texts[-1] if texts else "")
            t.cost_usd = ev.get("total_cost_usd")
            t.turns = ev.get("num_turns")
            t.stop_reason = ev.get("subtype", "")
            t.is_error = bool(ev.get("is_error"))
            t.permission_denials = len(ev.get("permission_denials") or [])
            u = ev.get("usage") or {}
            t.usage = Usage(
                input_tokens=u.get("input_tokens", 0),
                output_tokens=u.get("output_tokens", 0),
                cache_read_tokens=u.get("cache_read_input_tokens", 0),
                cache_write_tokens=u.get("cache_creation_input_tokens", 0),
            )
        else:
            t.unknown_events += 1
    if not t.final and texts:
        t.final = texts[-1]
    t.skills = _skills_from(t.steps)
    return t


def parse_codex(raw: str) -> Transcript:
    """Parse ``codex exec --json`` output."""
    t = Transcript(format="codex")
    usage = Usage()
    seen_usage = False
    turns = 0
    for ev in _lines(raw):
        t.events += 1
        kind = ev.get("type", "")
        if kind == "turn.completed":
            turns += 1
            u = ev.get("usage") or {}
            seen_usage = seen_usage or bool(u)
            usage.input_tokens += u.get("input_tokens", 0)
            usage.output_tokens += u.get("output_tokens", 0) + u.get("reasoning_output_tokens", 0)
            usage.cache_read_tokens += u.get("cached_input_tokens", 0)
            usage.cache_write_tokens += u.get("cache_write_input_tokens", 0)
        elif kind in ("turn.failed", "error"):
            t.is_error = True
            t.stop_reason = kind
        elif kind == "item.completed":
            item = ev.get("item") or {}
            itype = item.get("type")
            if itype == "agent_message":
                t.final = item.get("text", t.final)
            elif itype == "command_execution":
                t.steps.append(Step(tool="shell", args={"command": item.get("command", "")}))
            elif itype == "file_change":
                t.steps.append(Step(tool="file_change", args={"changes": item.get("changes", [])}))
            elif itype == "mcp_tool_call":
                name = f"mcp__{item.get('server', '')}__{item.get('tool', '')}"
                t.steps.append(Step(tool=name, args=item.get("arguments") or {}))
            elif itype == "web_search":
                t.steps.append(Step(tool="web_search", args={"query": item.get("query", "")}))
        elif kind in ("thread.started", "turn.started", "item.started", "item.updated"):
            continue
        else:
            t.unknown_events += 1
    t.usage = usage if seen_usage else None
    t.turns = turns or None
    t.stop_reason = t.stop_reason or ("completed" if turns else "")
    t.skills = _skills_from(t.steps)
    return t


def parse_cursor(raw: str) -> Transcript:
    """Parse ``agent -p --output-format stream-json`` output (Cursor CLI).

    Written from the documented sample at cursor.com/docs/cli/reference/output-format
    (read 2026-11-29). Tool calls arrive as ``{"<name>ToolCall": {"args": ...}}``;
    the stream reports no cost, token usage or turn count, so those stay None.
    """
    t = Transcript(format="cursor")
    texts: list[str] = []
    for ev in _lines(raw):
        t.events += 1
        kind = ev.get("type")
        if kind == "system" and ev.get("subtype") == "init":
            t.loaded = {k: ev[k] for k in ("model", "permissionMode") if k in ev}
        elif kind == "assistant":
            for block in (ev.get("message") or {}).get("content") or []:
                if block.get("type") == "text":
                    texts.append(block.get("text", ""))
        elif kind == "tool_call":
            if ev.get("subtype") != "started":
                continue
            for name, body in (ev.get("tool_call") or {}).items():
                tool = name.removesuffix("ToolCall")
                args = body.get("args") if isinstance(body, dict) else None
                t.steps.append(Step(tool=tool, args=args if isinstance(args, dict) else {}))
        elif kind == "result":
            t.final = texts[-1] if texts else ev.get("result", "")
            t.stop_reason = ev.get("subtype", "")
            t.is_error = bool(ev.get("is_error"))
        elif kind in ("user", "system", "thinking"):
            continue
        else:
            t.unknown_events += 1
    if not t.final and texts:
        t.final = texts[-1]
    t.skills = _skills_from(t.steps)
    return t


def parse_text(raw: str) -> Transcript:
    """Any CLI that prints plain text: the whole output is the final reply."""
    return Transcript(format="text", final=raw.strip())


PARSERS: dict[str, Callable[[str], Transcript]] = {
    "claude": parse_claude,
    "codex": parse_codex,
    "cursor": parse_cursor,
    "text": parse_text,
}
