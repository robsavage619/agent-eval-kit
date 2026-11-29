#!/usr/bin/env python3
"""Regenerate the README figures from real output, in a light and a dark variant.

    uv run python scripts/make_figures.py

- reliability-{light,dark}.svg: pass^k and pass@k from examples/support_agent/baseline.json
- ablation-{light,dark}.svg: runs the offline harness demo with and without the
  skill (5 trials per case, a few seconds) and draws the per-tag change
- trial-{light,dark}.svg: what one CLIAgent trial does

The charts are computed from runs, not drawn by hand, so the README cannot
drift from what the kit prints.
"""

from __future__ import annotations

import asyncio
from html import escape
from pathlib import Path

from agent_eval_kit import EvalRun, compare_runs, load_suite

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "docs" / "assets"
BASELINE = ROOT / "examples" / "support_agent" / "baseline.json"
DEMO = ROOT / "examples" / "harness_demo" / "evals.py"
FONT = "ui-sans-serif, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

# Series slots 1 and 2 of the dataviz reference palette, validated in both modes.
THEMES = {
    "light": {
        "ink": "#1f2328",
        "muted": "#59636e",
        "faint": "#818b98",
        "grid": "#d1d9e0",
        "panel": "#f6f8fa",
        "surface": "#ffffff",
        "s1": "#2a78d6",
        "s2": "#eb6834",
        "wash": "#2a78d61a",
    },
    "dark": {
        "ink": "#f0f6fc",
        "muted": "#9198a1",
        "faint": "#6e7681",
        "grid": "#3d444d",
        "panel": "#151b23",
        "surface": "#0d1117",
        "s1": "#3987e5",
        "s2": "#d95926",
        "wash": "#3987e526",
    },
}


def _svg(w: int, h: int, body: list[str], title: str) -> str:
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
            f'font-family="{FONT}" role="img" aria-label="{escape(title)}">',
            f"<title>{escape(title)}</title>",
            *body,
            "</svg>",
            "",
        ]
    )


def _text(x: float, y: float, s: str, size: int, fill: str, **kw: str) -> str:
    attrs = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in kw.items())
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" {attrs}>{escape(s)}</text>'
    )


def reliability(run: EvalRun, t: dict[str, str]) -> str:
    w, h = 760, 330
    left, right, top, bottom = 64, 150, 64, 46
    curve = run.reliability_curve()
    kmax, lo = len(curve), 0.8

    def x(k: int) -> float:
        return left + (k - 1) / (kmax - 1) * (w - left - right)

    def y(v: float) -> float:
        return top + (1 - (v - lo) / (1 - lo)) * (h - top - bottom)

    out = [
        _text(left, 26, "One run, two questions", 16, t["ink"], font_weight="600"),
        _text(
            left,
            46,
            f"{run.n_cases} cases x {run.repeats} trials. The gap between the lines is flakiness.",
            12.5,
            t["muted"],
        ),
    ]
    for v in (0.8, 0.85, 0.9, 0.95, 1.0):
        out.append(
            f'<line x1="{left}" x2="{w - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" '
            f'stroke="{t["grid"]}" stroke-width="1"/>'
        )
        out.append(_text(left - 10, y(v) + 4, f"{v:.0%}", 11.5, t["muted"], text_anchor="end"))
    for k, _, _ in curve:
        out.append(_text(x(k), h - bottom + 22, f"k = {k}", 11.5, t["muted"], text_anchor="middle"))
    for idx, color, label in ((1, t["s2"], "pass^k"), (2, t["s1"], "pass@k")):
        pts = " ".join(f"{x(c[0]):.1f},{y(c[idx]):.1f}" for c in curve)
        out.append(
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2" '
            'stroke-linejoin="round" stroke-linecap="round"/>'
        )
        for c in curve:
            out.append(
                f'<circle cx="{x(c[0]):.1f}" cy="{y(c[idx]):.1f}" r="4.5" fill="{color}" '
                f'stroke="{t["surface"]}" stroke-width="2"/>'
            )
        end = curve[-1]
        sub = "every one of k tries" if idx == 1 else "at least once in k"
        out.append(
            _text(
                w - right + 14,
                y(end[idx]) - 2,
                f"{label} {end[idx]:.0%}",
                13,
                t["ink"],
                font_weight="600",
            )
        )
        out.append(_text(w - right + 14, y(end[idx]) + 14, sub, 11, t["muted"]))
    return _svg(w, h, out, "pass^k falls and pass@k rises as k grows")


def ablation(base: EvalRun, curr: EvalRun, t: dict[str, str]) -> str:
    cmp = compare_runs(base, curr, mode="ablation")
    scored = [c for c in cmp.changes if c.baseline_pass_rate is not None]
    rows: list[tuple[str, int, float, float]] = [
        ("All cases", len(scored), cmp.baseline_pass_rate, cmp.current_pass_rate)
    ]
    for tag in ("fix", "routing", "injection", "question"):
        group = [c for c in scored if tag in c.tags]
        if group:
            b = sum(c.baseline_pass_rate or 0.0 for c in group) / len(group)
            n = sum(c.current_pass_rate or 0.0 for c in group) / len(group)
            rows.append((tag, len(group), b, n))

    w, row_h = 760, 46
    left, right, top = 150, 130, 92
    h = top + row_h * len(rows) + 64
    lo = 0.6

    def x(v: float) -> float:
        return left + (v - lo) / (1 - lo) * (w - left - right)

    out = [
        _text(
            24,
            28,
            "Does the fix-failing-test skill earn its place?",
            16,
            t["ink"],
            font_weight="600",
        ),
        _text(
            24,
            48,
            "Simulated agent. Same 12 cases, 5 trials each, harness with and without the skill.",
            12.5,
            t["muted"],
        ),
    ]
    lx = w - right - 214
    for i, (color, label) in enumerate(((t["s2"], "without skill"), (t["s1"], "with skill"))):
        cx = lx + i * 112
        out.append(f'<circle cx="{cx}" cy="70" r="5" fill="{color}"/>')
        out.append(_text(cx + 10, 74, label, 12, t["ink"]))
    for v in (0.6, 0.7, 0.8, 0.9, 1.0):
        out.append(
            f'<line x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{top - 8}" '
            f'y2="{top + row_h * len(rows) - 14}" stroke="{t["grid"]}" stroke-width="1"/>'
        )
        out.append(
            _text(
                x(v),
                top + row_h * len(rows) + 4,
                f"{v:.0%}",
                11.5,
                t["muted"],
                text_anchor="middle",
            )
        )
    out.append(_text(w - right + 22, top - 14, "change", 11, t["muted"]))
    for i, (name, n, b, c) in enumerate(rows):
        cy = top + i * row_h + 12
        bold = "600" if i == 0 else "400"
        out.append(_text(24, cy + 4, name, 13.5, t["ink"], font_weight=bold))
        out.append(_text(24, cy + 19, f"{n} case{'s' if n != 1 else ''}", 11, t["muted"]))
        if abs(c - b) > 1e-9:
            out.append(
                f'<line x1="{x(b):.1f}" x2="{x(c):.1f}" y1="{cy}" y2="{cy}" '
                f'stroke="{t["faint"]}" stroke-width="2" stroke-linecap="round"/>'
            )
        for v, color in ((b, t["s2"]), (c, t["s1"])):
            out.append(
                f'<circle cx="{x(v):.1f}" cy="{cy}" r="6" fill="{color}" '
                f'stroke="{t["surface"]}" stroke-width="2"/>'
            )
        delta = (c - b) * 100
        out.append(
            _text(
                w - right + 22,
                cy + 5,
                f"{delta:+.1f} pts",
                13.5,
                t["ink"],
                font_weight=bold,
                font_family=MONO,
            )
        )
    lo_ci, hi_ci = cmp.pass_rate_delta_ci
    bc = cmp.baseline_effort.get("cost_per_pass") or 0.0
    cc = cmp.current_effort.get("cost_per_pass") or 0.0
    foot = top + row_h * len(rows) + 34
    out.append(
        _text(
            24,
            foot,
            f"Overall {cmp.pass_rate_delta * 100:+.1f} pts, 95% CI {lo_ci * 100:+.1f} to "
            f"{hi_ci * 100:+.1f}, permutation p = {cmp.pass_rate_p:.2f}: within noise at "
            "12 cases.",
            12,
            t["muted"],
        )
    )
    out.append(
        _text(
            24,
            foot + 18,
            f"Per-tag rows are a breakdown, not a test. Cost per passing trial ${bc:.4f} without, ${cc:.4f} with.",
            12,
            t["muted"],
        )
    )
    return _svg(w, h, out, "Pass rate by tag with and without the skill")


def trial(t: dict[str, str]) -> str:
    w, h = 1040, 300
    out = [
        "<defs>"
        f'<marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        f'markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" '
        f'fill="{t["faint"]}"/></marker></defs>'
    ]

    def box(x: float, y: float, bw: float, bh: float, title: str, sub: str, accent: bool = False):
        fill = t["wash"] if accent else t["panel"]
        stroke = t["s1"] if accent else t["grid"]
        out.append(
            f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="10" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1"/>'
        )
        out.append(_text(x + 14, y + 24, title, 13.5, t["ink"], font_weight="600"))
        for j, line in enumerate(sub.split("\n")):
            out.append(_text(x + 14, y + 43 + j * 16, line, 11.5, t["muted"], font_family=MONO))

    def arrow(x1: float, y1: float, x2: float, y2: float) -> None:
        out.append(
            f'<path d="M{x1} {y1} C{(x1 + x2) / 2} {y1} {(x1 + x2) / 2} {y2} {x2} {y2}" '
            f'fill="none" stroke="{t["faint"]}" stroke-width="1.5" marker-end="url(#a)"/>'
        )

    col = [20, 250, 440, 640, 850]
    inputs = [
        ("Fixture repo", "your code + tests"),
        ("Harness", "AGENTS.md  skills\nhooks  .mcp.json"),
        ("Case", "prompt  planted files"),
    ]
    ys = [20, 108, 210]
    hs = [64, 80, 64]
    for (title, sub), y, bh in zip(inputs, ys, hs, strict=True):
        box(col[0], y, 190, bh, title, sub)
        arrow(col[0] + 190, y + bh / 2, col[1], 150)
    box(col[1], 112, 150, 76, "Fresh workspace", "temp folder\noutside any repo")
    arrow(col[1] + 150, 150, col[2], 150)
    box(col[2], 104, 160, 92, "Agent CLI", "claude -p\ncodex exec\nany command", accent=True)
    evidence = [
        ("Transcript", "tool calls  skills\nturns  tokens  $"),
        ("Workspace diff", "added  changed  deleted"),
        ("Check", "your tests, exit code"),
    ]
    eys, ehs = [20, 122, 206], [80, 64, 64]
    for (title, sub), y, bh in zip(evidence, eys, ehs, strict=True):
        arrow(col[2] + 160, 150, col[3], y + bh / 2)
        box(col[3], y, 170, bh, title, sub)
        arrow(col[3] + 170, y + bh / 2, col[4], 104)
    box(col[4], 60, 170, 88, "OutcomeJudge", "every check named\nin expected", accent=False)
    arrow(col[4] + 85, 148, col[4] + 85, 176)
    box(col[4], 176, 170, 88, "Per-case stats", "pass^k  intervals\nablation  gates")
    return _svg(w, h, out, "What one CLIAgent trial does, from fixture to statistics")


async def _ablation_runs() -> tuple[EvalRun, EvalRun]:
    without = await load_suite(f"{DEMO}:without_skill").run(repeats=5)
    with_skill = await load_suite(f"{DEMO}:suite").run(repeats=5)
    return without, with_skill


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    base = EvalRun.model_validate_json(BASELINE.read_text())
    without, with_skill = asyncio.run(_ablation_runs())
    for name, theme in THEMES.items():
        for stem, svg in (
            ("reliability", reliability(base, theme)),
            ("ablation", ablation(without, with_skill, theme)),
            ("trial", trial(theme)),
        ):
            path = ASSETS / f"{stem}-{name}.svg"
            path.write_text(svg)
            print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
