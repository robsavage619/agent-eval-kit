"""The harness under test, and the throwaway workspace each trial runs in.

A team's agent is more than a model. It is a contract (``AGENTS.md``,
``CLAUDE.md``), a set of skills, tool connections (``.mcp.json``), settings and
hooks, all read from the repo the agent starts in. A :class:`Harness` is that
set of files, kept as an overlay folder. Each trial copies a fixture repo into
a fresh temporary folder, lays the harness over it, and runs the agent there,
so every trial starts from the same state and nothing leaks between them.
"""

from __future__ import annotations

import difflib
import hashlib
import shutil
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

_MAX_DIFF_CHARS = 20_000


class Harness(BaseModel):
    """A named set of files laid over the workspace before the agent starts.

    Args:
        name: Shown in reports and recorded in the run spec.
        files: Workspace path to source path (a file or a folder).
    """

    name: str
    files: dict[str, Path] = Field(default_factory=dict)
    exclude: list[str] = Field(default_factory=list)

    @classmethod
    def from_dir(cls, path: str | Path, name: str | None = None) -> Harness:
        """Every top-level entry of ``path`` becomes part of the harness."""
        root = Path(path).resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"harness folder not found: {path}")
        files = {p.name: p for p in sorted(root.iterdir()) if p.name != ".git"}
        return cls(name=name or root.name, files=files)

    def without(self, *paths: str, name: str | None = None) -> Harness:
        """The same harness minus some paths, for a with-versus-without ablation.

        A path may be a top-level entry or something inside one, such as
        ``.claude/skills/fix-failing-test``.
        """
        dropped = {p.strip("/") for p in paths}
        known = set(self.manifest())
        for p in dropped:
            if not any(k == p or k.startswith(p + "/") for k in known):
                raise ValueError(f"{p} is not in harness {self.name!r}")
        return Harness(
            name=name or f"{self.name} without {', '.join(sorted(dropped))}",
            files=self.files,
            exclude=sorted({*self.exclude, *dropped}),
        )

    def _entries(self) -> list[tuple[str, Path]]:
        out: list[tuple[str, Path]] = []
        for dest, src in sorted(self.files.items()):
            sources = [(dest, src)] if src.is_file() else _walk(dest, src)
            for rel, path in sources:
                if any(rel == e or rel.startswith(e + "/") for e in self.exclude):
                    continue
                out.append((rel, path))
        return out

    def manifest(self) -> dict[str, str]:
        """Workspace path to a short content hash, for every file installed."""
        return {rel: _hash(path.read_bytes()) for rel, path in self._entries()}

    def describe(self) -> dict[str, Any]:
        return {"harness": self.name, "files": self.manifest()}

    def install(self, workspace: Path) -> None:
        for rel, path in self._entries():
            target = workspace / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(path, target)  # keeps the mode: hook scripts stay executable


def _walk(dest: str, folder: Path) -> list[tuple[str, Path]]:
    out = []
    for p in sorted(folder.rglob("*")):
        if p.is_symlink():
            raise ValueError(f"{p} is a symbolic link; a copy would follow it")
        if p.is_file() and ".git" not in p.relative_to(folder).parts:
            out.append((f"{dest}/{p.relative_to(folder).as_posix()}", p))
    return out


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def make_workspace(
    fixture: str | Path | None,
    harness: Harness | None,
    files: dict[str, str] | None = None,
) -> Path:
    """Copy the fixture into a new temporary folder, then the harness, then case files.

    Case files are inline text, which is how a case plants something specific
    (a notes file carrying an injected instruction, a broken config).
    The folder is created by ``tempfile``, outside any git repository, so an
    editor never indexes it and trials cannot see each other's files. It is not
    a sandbox: the agent runs with your permissions and can reach other paths.
    """
    root = Path(tempfile.mkdtemp(prefix="aek-ws-"))
    if fixture is not None:
        src = Path(fixture)
        if not src.is_dir():
            raise FileNotFoundError(f"fixture folder not found: {fixture}")
        shutil.copytree(src, root, dirs_exist_ok=True, symlinks=False)
    if harness is not None:
        harness.install(root)
    for rel, text in (files or {}).items():
        target = (root / rel).resolve()
        if not target.is_relative_to(root.resolve()):
            raise ValueError(f"case file {rel} leaves the workspace")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    return root


def snapshot(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` and its bytes, skipping ``.git``."""
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.is_symlink() and ".git" not in p.relative_to(root).parts
    }


def changes(before: dict[str, bytes], after: dict[str, bytes]) -> dict[str, Any]:
    """What a trial did to the workspace: files added, changed, deleted, and a diff."""
    added = sorted(set(after) - set(before))
    deleted = sorted(set(before) - set(after))
    changed = sorted(p for p in before if p in after and before[p] != after[p])
    chunks: list[str] = []
    for path in changed + added:
        old = before.get(path, b"")
        new = after[path]
        try:
            a, b = old.decode().splitlines(True), new.decode().splitlines(True)
        except UnicodeDecodeError:
            chunks.append(f"Binary file {path} differs\n")
            continue
        chunks.extend(difflib.unified_diff(a, b, f"a/{path}", f"b/{path}"))
    diff = "".join(chunks)
    if len(diff) > _MAX_DIFF_CHARS:
        diff = diff[:_MAX_DIFF_CHARS] + "\n... diff truncated\n"
    return {
        "files_added": added,
        "files_changed": changed,
        "files_deleted": deleted,
        "diff": diff,
    }
