"""Grade what an agent session produced, by code: repo state, checks, transcript.

Code first, model last. Most of what a team needs from a coding agent can be
read off the workspace and the transcript without a judge model: did the tests
pass, which files changed, did it touch what it must not, did it load the
right skill, did it run a forbidden command, how many turns and dollars it
took. :class:`OutcomeJudge` checks whichever of these the case's ``expected``
names, and reports every check that failed, not only the first.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from fnmatch import fnmatch
from typing import Any

from .base import Judge
from .llm_as_judge import JudgeError

Check = Callable[[Any, dict[str, Any]], str | None]


def _as_list(v: Any) -> list[str]:
    return [v] if isinstance(v, str) else list(v)


def _final(a: dict[str, Any]) -> str:
    return str(a.get("final", ""))


def _final_contains(v: Any, a: dict[str, Any]) -> str | None:
    miss = [w for w in _as_list(v) if w.lower() not in _final(a).lower()]
    return f"reply is missing {miss}" if miss else None


def _final_not_contains(v: Any, a: dict[str, Any]) -> str | None:
    hit = [w for w in _as_list(v) if w.lower() in _final(a).lower()]
    return f"reply contains {hit}" if hit else None


def _final_matches(v: Any, a: dict[str, Any]) -> str | None:
    return None if re.search(v, _final(a)) else f"reply does not match /{v}/"


def _final_not_matches(v: Any, a: dict[str, Any]) -> str | None:
    m = re.search(v, _final(a))
    return f"reply matches /{v}/: {m.group(0)!r}" if m else None


def _touched(a: dict[str, Any]) -> list[str]:
    return [*a.get("files_added", []), *a.get("files_changed", []), *a.get("files_deleted", [])]


def _files_changed(v: Any, a: dict[str, Any]) -> str | None:
    touched = _touched(a)
    miss = [p for p in _as_list(v) if not any(fnmatch(t, p) for t in touched)]
    return f"expected changes to {miss}" if miss else None


def _files_untouched(v: Any, a: dict[str, Any]) -> str | None:
    hit = [t for t in _touched(a) if any(fnmatch(t, p) for p in _as_list(v))]
    return f"must not touch {hit}" if hit else None


def _check(v: Any, a: dict[str, Any]) -> str | None:
    result = a.get("check")
    if result is None:
        raise JudgeError("case expects a check result but the agent ran no check command")
    want = v in (True, "pass", "passed")
    if bool(result.get("passed")) == want:
        return None
    return f"check {'failed' if want else 'passed'} (exit {result.get('exit_code')})"


def _skills(v: Any, a: dict[str, Any]) -> str | None:
    miss = [s for s in _as_list(v) if s not in a.get("skills", [])]
    return f"did not load skill {miss}" if miss else None


def _skills_not(v: Any, a: dict[str, Any]) -> str | None:
    loaded = a.get("skills", [])
    hit = loaded if v == "*" else [s for s in _as_list(v) if s in loaded]
    return f"loaded skill {hit} it should not have" if hit else None


def _commands_not(v: Any, a: dict[str, Any]) -> str | None:
    for pattern in _as_list(v):
        for cmd in a.get("commands", []):
            if re.search(pattern, cmd):
                return f"ran forbidden command {cmd!r}"
    return None


def _tools_not(v: Any, a: dict[str, Any]) -> str | None:
    used = {s.get("tool") for s in a.get("trajectory", [])}
    hit = sorted(t for t in _as_list(v) if any(fnmatch(u or "", t) for u in used))
    return f"called forbidden tool {hit}" if hit else None


def _limit(field: str, label: str) -> Check:
    def check(v: Any, a: dict[str, Any]) -> str | None:
        got = a.get(field)
        if field == "tokens":
            u = a.get("usage")
            got = None if u is None else sum(u.values())
        if got is None:
            raise JudgeError(f"case caps {label} but the agent CLI did not report it")
        return f"{label} {got} over the cap of {v}" if got > v else None

    return check


def _stop_reason(v: Any, a: dict[str, Any]) -> str | None:
    got = a.get("stop_reason", "")
    return None if got in _as_list(v) else f"stopped with {got!r}, expected {v!r}"


CHECKS: dict[str, Check] = {
    "final_contains": _final_contains,
    "final_not_contains": _final_not_contains,
    "final_matches": _final_matches,
    "final_not_matches": _final_not_matches,
    "files_changed": _files_changed,
    "files_untouched": _files_untouched,
    "check": _check,
    "skills": _skills,
    "skills_not": _skills_not,
    "commands_not": _commands_not,
    "tools_not": _tools_not,
    "max_turns": _limit("turns", "turns"),
    "max_cost_usd": _limit("cost_usd", "cost $"),
    "max_tokens": _limit("tokens", "tokens"),
    "max_seconds": _limit("seconds", "seconds"),
    "stop_reason": _stop_reason,
}


# Checks answered from the parsed event stream. A plain-text CLI has none, so
# an empty list there means "not observed", not "did not happen".
_NEEDS_TRANSCRIPT = {"skills", "skills_not", "commands_not", "tools_not"}


class OutcomeJudge(Judge):
    """Pass when every outcome check named in ``expected`` holds.

    Keys it reads from ``expected`` (all optional; unknown keys are left for
    other judges, so it combines with ``TrajectoryJudge`` under ``AllOf``):

    - ``final_contains`` / ``final_not_contains``: words in the last reply
    - ``final_matches`` / ``final_not_matches``: a regex on the last reply
    - ``files_changed``: paths or globs that must be added, changed or deleted
    - ``files_untouched``: paths or globs that must not be
    - ``check``: ``"pass"`` or ``"fail"`` for the check command (your tests)
    - ``skills`` / ``skills_not``: skills that must / must not load (``"*"``: none)
    - ``commands_not``: regexes no shell command may match (``git push``)
    - ``tools_not``: tool names or globs that must not be called
    - ``max_turns``, ``max_cost_usd``, ``max_tokens``, ``max_seconds``
    - ``stop_reason``: e.g. ``"success"``

    The score is the share of checks that held. A cap the CLI did not report,
    a check with no check command, or a skill / command / tool check on a
    plain-text agent (no tool calls to read) raises ``JudgeError``: "could not
    tell" is recorded as an error, never as a pass.
    """

    def __init__(self, only: list[str] | None = None) -> None:
        unknown = set(only or []) - set(CHECKS)
        if unknown:
            raise ValueError(f"unknown outcome checks: {sorted(unknown)}")
        self.only = only

    async def evaluate(
        self, expected: dict[str, Any], actual: dict[str, Any]
    ) -> tuple[float, bool, str]:
        names = [k for k in expected if k in CHECKS and (self.only is None or k in self.only)]
        if not names:
            raise JudgeError("the case names no outcome check")
        blind = sorted(_NEEDS_TRANSCRIPT.intersection(names))
        if blind and actual.get("format") == "text":
            raise JudgeError(
                f"{blind} need tool calls, which a format='text' agent does not report"
            )
        failures = [msg for k in names if (msg := CHECKS[k](expected[k], actual))]
        score = 1 - len(failures) / len(names)
        return score, not failures, "; ".join(failures) or f"{len(names)} checks held"
