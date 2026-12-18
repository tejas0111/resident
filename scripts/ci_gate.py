#!/usr/bin/env python3
"""ci_gate.py -- a CI gate on the context budget: does the task's working set fit?

    python3 scripts/ci_gate.py ROOT --task TASK --budgets 200k,1m --window 4000000

For each budget it packs the working set with resident.build_pack(max_total_tokens=B)
and reports packed files, packed tokens (estimate), coverage, and what fell outside.
It fails when the whole working set is larger than the window, or when a file changed
since HEAD fell outside a budget. Stdlib only, Python 3.10+.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import resident  # noqa: E402

MAX_OUTSIDE = 20


def parse_budget(text: str, total: int) -> int:
    s = text.strip().lower()
    if s in ("whole", "all", "full"):
        return total
    mult = {"k": 1_000, "m": 1_000_000}.get(s[-1:], 1)
    num = s[:-1] if s[-1:] in ("k", "m") else s
    return int(float(num) * mult)


def parse_budgets(text: str, total: int) -> list[int]:
    out = []
    for item in text.split(","):
        if not item.strip():
            continue
        try:
            budget = parse_budget(item, total)
        except ValueError:
            raise ValueError(f"bad budget: {item.strip()!r} (use 200k, 1m, 4000000 or whole)") from None
        if budget <= 0:
            raise ValueError(f"budget must be positive: {item.strip()!r}")
        out.append(budget)
    if not out:
        raise ValueError("no budgets given")
    return sorted(set(out))


def changed_paths(root: Path) -> list[str]:
    """Tracked files that differ from HEAD (staged or unstaged). Untracked files are not listed."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "diff", "--name-only", "HEAD"],
            capture_output=True, text=True, check=False,
        )
    except OSError:
        return []
    if proc.returncode != 0:
        return []
    return sorted({line.strip() for line in proc.stdout.splitlines() if line.strip()})


def task_text(task: str) -> str:
    path = Path(task)
    return path.read_text(encoding="utf-8") if path.is_file() else task


def evaluate(root: Path, task: str, budget_text: str, window: int, changed_only: bool = False) -> dict:
    files, skipped = resident.collect_files(root)
    total = sum(f.tokens for f in files)
    budgets = parse_budgets(budget_text, total)
    changed = changed_paths(root)
    changed_set = set(changed)

    rows = []
    for budget in budgets:
        _, included, _ = resident.build_pack(root, files, task, window, max_total_tokens=budget)
        packed = {f.path for f in included}
        tokens = sum(f.tokens for f in included)
        outside = [f for f in files if f.path not in packed]
        if changed_only:
            outside.sort(key=lambda f: (f.path not in changed_set, f.path))
        rows.append({
            "budget": budget,
            "files": len(included),
            "tokens_estimate": tokens,
            "coverage": round(tokens / total * 100, 1) if total else 0.0,
            "outside_total": len(outside),
            "outside": [f.path for f in outside[:MAX_OUTSIDE]],
            "changed_outside": sorted(f.path for f in outside if f.path in changed_set),
        })

    window_ok = total <= window
    return {
        "root": str(root.resolve()),
        "task": task,
        "window": window,
        "whole": {"files": len(files), "tokens_estimate": total, "skipped": len(skipped)},
        "changed": changed,
        "budgets": rows,
        "window_ok": window_ok,
        "failed": not window_ok or any(r["changed_outside"] for r in rows),
        "note": "token counts are chars/4 planning estimates, not tokenizer or billing numbers",
    }


def render_text(rep: dict) -> str:
    out = [
        f"Context budget gate: {rep['root']}",
        f"working set: {rep['whole']['files']} files, ~{resident.fmt_tokens(rep['whole']['tokens_estimate'])} tokens (estimate)",
        f"window: ~{resident.fmt_tokens(rep['window'])} -- {'OK' if rep['window_ok'] else 'OVER'}",
        "",
    ]
    if rep["changed"]:
        out += [f"changed since HEAD: {len(rep['changed'])} file(s)", ""]
    for r in rep["budgets"]:
        out.append(f"== budget {resident.fmt_tokens(r['budget'])} ==")
        out.append(f"packed: {r['files']} file(s), ~{resident.fmt_tokens(r['tokens_estimate'])} tokens (estimate)")
        out.append(f"coverage: {r['coverage']}% of the whole working set")
        out.append(f"outside the pack ({r['outside_total']} file(s)):")
        out += [f"  - {p}" for p in r["outside"]]
        if r["outside_total"] > len(r["outside"]):
            out.append(f"  ... and {r['outside_total'] - len(r['outside'])} more")
        if r["changed_outside"]:
            out.append("changed files outside the budget:")
            out += [f"  ! {p}" for p in r["changed_outside"]]
        out.append("")
    if not rep["window_ok"]:
        out.append(f"FAIL: working set ~{resident.fmt_tokens(rep['whole']['tokens_estimate'])} exceeds the window ~{resident.fmt_tokens(rep['window'])}")
    if rep["failed"]:
        out.append("FAIL: the context budget gate did not pass")
    else:
        out.append("PASS: the working set fits the window and every changed file fits its budget")
    return "\n".join(out)


def render_summary(rep: dict) -> str:
    out = [
        "## Context budget gate",
        "",
        f"Working set: {rep['whole']['files']} files, ~{resident.fmt_tokens(rep['whole']['tokens_estimate'])} tokens "
        f"(estimate). Window ~{resident.fmt_tokens(rep['window'])}: "
        + ("OK." if rep["window_ok"] else "**OVER.**"),
        "",
        "| Budget | Files | ~Tokens (estimate) | Coverage |",
        "| --- | --- | --- | --- |",
    ]
    out += [
        f"| {resident.fmt_tokens(r['budget'])} | {r['files']} | {resident.fmt_tokens(r['tokens_estimate'])} | {r['coverage']}% |"
        for r in rep["budgets"]
    ]
    out += ["", "### Changed files outside the budget", ""]
    hits = [(r["budget"], p) for r in rep["budgets"] for p in r["changed_outside"]]
    if hits:
        out += [f"- `{p}` (budget {resident.fmt_tokens(b)})" for b, p in hits]
    else:
        out.append("- None.")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="ci_gate", description="Fail CI when a task's context budget no longer fits the working set.")
    p.add_argument("root", help="repository to measure")
    p.add_argument("--task", required=True, help="task text, or a file containing it")
    p.add_argument("--budgets", default="200k,1m", help="comma-separated budgets: 200k,1m,whole (default: 200k,1m)")
    p.add_argument("--window", type=int, default=resident.WINDOW_DEFAULT, help="model context window in tokens")
    p.add_argument("--changed-only", action="store_true", help="put files changed since HEAD first in the outside list")
    p.add_argument("--warn", action="store_true", help="report failures but exit 0")
    p.add_argument("--summary", metavar="FILE", help="append a Markdown section here (default: $GITHUB_STEP_SUMMARY)")
    p.add_argument("--json", action="store_true", help="print one machine-readable object instead of the report")
    a = p.parse_args(argv)

    root = Path(a.root)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    if a.window <= 0:
        print("error: --window must be positive", file=sys.stderr)
        return 2
    try:
        rep = evaluate(root, task_text(a.task), a.budgets, a.window, a.changed_only)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    summary = a.summary or os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        path = Path(summary)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(render_summary(rep) + "\n\n")

    print(json.dumps(rep, indent=2) if a.json else render_text(rep))
    if rep["failed"] and not a.warn:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
