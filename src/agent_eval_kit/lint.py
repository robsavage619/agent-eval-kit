"""Static checks on a harness folder. No model, no tokens, run on every change.

The cheapest eval is the one that never starts an agent. Before any trial,
``aek lint`` reads the contract, the skills and the config files and fails on
what can be decided from the page:

- a skill whose frontmatter breaks the Agent Skills spec (agentskills.io):
  ``name`` 1-64 lowercase letters, digits and single hyphens, equal to its
  folder; ``description`` 1-1024 characters
- two skills with the same name (one folder copied into two skill dirs)
- two skill descriptions that share most of their words (a word-overlap
  heuristic: it finds copies and near copies, not skills that mean the same
  thing in different words; only a run shows which skill the agent picks)
- a relative link in a contract or skill that points at nothing
- a JSON config (``.mcp.json``, ``settings.json``) that does not parse
- an always-on layer over budget: the contract plus every skill's name and
  description is loaded into every session, and every engineer pays for it in
  every session

Token counts are estimated at four characters per token, and every contract
file found is counted, though one tool reads only some of them (Claude Code
reads ``CLAUDE.md``, Codex ``AGENTS.md``). Read the total as an upper bound.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

CONTRACTS = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md")
_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
_WORD = re.compile(r"[a-z][a-z-]+")
_STOP = set(
    [
        "the",
        "and",
        "for",
        "with",
        "when",
        "use",
        "this",
        "that",
        "from",
        "into",
        "your",
        "you",
        "are",
        "any",
        "not",
        "but",
        "its",
        "can",
        "use",
        "uses",
        "using",
        "user",
        "users",
        "asks",
        "ask",
        "says",
        "about",
        "what",
        "which",
        "how",
    ]
)
_BODY_LINES = 500


class Finding(BaseModel):
    level: Literal["error", "warning"]
    path: str
    message: str


class LintReport(BaseModel):
    root: str
    findings: list[Finding] = Field(default_factory=list)
    always_on_tokens: int = 0
    always_on_budget: int = 0
    breakdown: dict[str, int] = Field(default_factory=dict)
    skills: list[str] = Field(default_factory=list)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "error"]


def _tokens(text: str) -> int:
    return (len(text) + 3) // 4


def _frontmatter(text: str) -> tuple[dict[str, str], str] | None:
    """The ``key: value`` pairs between the opening ``---`` lines, and the body.

    A YAML subset: one line per key, with ``>`` / ``|`` blocks folded. Enough
    for name and description without adding a YAML dependency.
    """
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end == -1:
        return None
    meta: dict[str, str] = {}
    key = None
    for line in text[3:end].splitlines():
        if not line.strip():
            continue
        if line[:1] in (" ", "\t") and key:
            meta[key] = (meta[key] + " " + line.strip()).strip()
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()
        meta[key] = "" if value in (">", "|", ">-", "|-") else value.strip("'\"")
    return meta, text[end + 4 :]


def _content_words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 3}


def lint_harness(
    root: str | Path, always_on_budget: int = 2_000, similarity: float = 0.6
) -> LintReport:
    """Check a harness folder. See the module docstring for what is checked.

    Args:
        root: The harness overlay, or a repo with a contract and skill folders.
        always_on_budget: Most tokens the always-on layer may take.
        similarity: Jaccard overlap of description content words above which
            two skills are reported as rivals.

    Returns:
        Findings, the always-on token estimate and its breakdown.
    """
    base = Path(root)
    if not base.is_dir():
        raise FileNotFoundError(f"harness folder not found: {root}")
    rep = LintReport(root=str(base), always_on_budget=always_on_budget)

    def add(level: Literal["error", "warning"], path: Path, msg: str) -> None:
        rep.findings.append(Finding(level=level, path=str(path.relative_to(base)), message=msg))

    texts: list[Path] = []
    for name in CONTRACTS:
        path = base / name
        if path.is_file():
            rep.breakdown[name] = _tokens(path.read_text())
            texts.append(path)

    seen: dict[str, Path] = {}
    descriptions: dict[str, tuple[Path, set[str]]] = {}
    for skill_md in sorted(base.rglob("SKILL.md")):
        if ".git" in skill_md.parts:
            continue
        texts.append(skill_md)
        parsed = _frontmatter(skill_md.read_text())
        if parsed is None:
            add("error", skill_md, "no frontmatter (--- name/description ---)")
            continue
        meta, body = parsed
        name, desc = meta.get("name", ""), meta.get("description", "")
        folder = skill_md.parent.name
        if not name:
            add("error", skill_md, "frontmatter has no name")
        elif len(name) > 64 or not _NAME.match(name):
            add("error", skill_md, f"name {name!r}: 1-64 lowercase letters, digits, hyphens")
        elif name != folder:
            add("error", skill_md, f"name {name!r} does not match its folder {folder!r}")
        if not desc:
            add("error", skill_md, "frontmatter has no description, so it can never trigger")
        elif len(desc) > 1024:
            add("error", skill_md, f"description is {len(desc)} characters; the limit is 1024")
        if len(body.splitlines()) > _BODY_LINES:
            add("warning", skill_md, f"body over {_BODY_LINES} lines; move detail to references/")
        key = name or folder
        if key in seen:
            add("warning", skill_md, f"skill {key!r} also at {seen[key].relative_to(base)}")
            continue
        seen[key] = skill_md
        rep.skills.append(key)
        rep.breakdown[f"skill:{key}"] = _tokens(f"{name}: {desc}")
        descriptions[key] = (skill_md, _content_words(desc))

    names = sorted(descriptions)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            wa, wb = descriptions[a][1], descriptions[b][1]
            if wa and wb and len(wa & wb) / len(wa | wb) >= similarity:
                add(
                    "warning",
                    descriptions[b][0],
                    f"description shares most of its words with {a!r}; check which one the agent picks",
                )

    for path in texts:
        for target in _LINK.findall(path.read_text()):
            if "://" in target or target.startswith("mailto:"):
                continue
            if not (path.parent / target).exists():
                add("error", path, f"link to {target} points at nothing")

    for cfg in [*base.rglob("*.json")]:
        if ".git" in cfg.parts or "node_modules" in cfg.parts:
            continue
        try:
            json.loads(cfg.read_text())
        except json.JSONDecodeError as exc:
            add("error", cfg, f"not valid JSON: {exc.msg} at line {exc.lineno}")

    rep.always_on_tokens = sum(rep.breakdown.values())
    if rep.always_on_tokens > always_on_budget:
        rep.findings.append(
            Finding(
                level="error",
                path=".",
                message=(
                    f"always-on layer is about {rep.always_on_tokens} tokens; "
                    f"the budget is {always_on_budget}"
                ),
            )
        )
    return rep
