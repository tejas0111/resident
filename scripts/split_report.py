#!/usr/bin/env python3
"""Split-diff report: per fact, what each arm recovered and how deep its evidence sits.

One self-contained HTML page: every fact in a sealed key, the offset of its evidence in
the pack's load order, and the status of each arm (whole request, truncations, retrieval).
It is the "what the short window could not know" view, generated from shipped artifacts.

    python3 scripts/split_report.py --key key.md --root /path/to/repo \
      --arm whole=answer.md --arm 200k=split/200k-truncation.answer.md \
      --out split-report.html
"""

from __future__ import annotations

import argparse
import html
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import resident  # noqa: E402
import score_run  # noqa: E402

GOOD = {"COVERED"}


def offsets(root: Path) -> tuple[dict[str, int], int]:
    files, _ = resident.collect_files(root)
    ordered = resident.suggest_load_order(files)
    off, run = {}, 0
    for f in ordered:
        off[f.path] = run
        run += f.tokens
    return off, run


def build_page(key: str, root: Path, arms: list[tuple[str, str]]) -> tuple[str, dict]:
    facts = score_run.parse_key(Path(key).read_text(encoding="utf-8"))
    off, total = offsets(root)
    scored = []
    for name, answer in arms:
        text = Path(answer).read_text(encoding="utf-8", errors="replace")
        rows = score_run.score(facts, text)
        scored.append((name, rows))

    summary = {"facts": len(facts), "repo_tokens": total, "arms": {}}
    for name, rows in scored:
        summary["arms"][name] = sum(1 for r in rows if r["status"] in GOOD)

    head = "".join(f"<th>{html.escape(n)}</th>" for n, _ in scored)
    body = []
    for i, (claim, path) in enumerate(facts):
        pos = off.get(path)
        depth = "deep" if pos is not None and pos > 200_000 else "early"
        cells = "".join(
            f'<td class="{("ok" if rows[i]["status"] in GOOD else "miss")}">{html.escape(rows[i]["status"])}</td>'
            for _, rows in scored
        )
        body.append(
            f'<tr class="{depth}"><td>{i + 1}</td><td><code>{html.escape(path)}</code></td>'
            f"<td>{html.escape(claim[:110])}</td>"
            f"<td>{resident.fmt_tokens(pos) if pos is not None else '?'}</td>{cells}</tr>"
        )
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Resident split-diff</title>
<style>
body{{font:15px/1.5 ui-monospace,monospace;max-width:70rem;margin:3rem auto;padding:0 1rem;background:#0b0c0d;color:#ece9df}}
table{{border-collapse:collapse;width:100%;margin:1rem 0}}td,th{{border:1px solid #333;padding:.3rem .6rem;text-align:left;vertical-align:top}}
th{{background:#1a1b1c}}tr.deep td:nth-child(4){{color:#ffe237;font-weight:600}}
td.ok{{color:#7ddc8a}}td.miss{{color:#e07a5f}}code{{color:#ffe237}}
.legend span{{margin-right:1.2rem}}h1{{font-weight:600}}
</style></head><body>
<h1>Split-diff: what each window could recover</h1>
<p>{summary['facts']} key facts · repository ~{resident.fmt_tokens(total)} tokens · offsets are the start of each evidence file in dependency load order.</p>
<p class="legend"><span>yellow offset = evidence starts after 200k</span><span>green = fact covered</span><span>red = missed</span></p>
<table><tr><th>#</th><th>evidence path</th><th>fact</th><th>offset</th>{head}</tr>
{''.join(body)}
</table>
<p>The point: a fact whose evidence starts beyond an arm's budget cannot be recovered by that arm, however good its retrieval. Facts marked deep that only the whole arm recovered are the ones a short window could not know.</p>
</body></html>"""
    return page, summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="split_report", description=__doc__.splitlines()[0])
    p.add_argument("--key", required=True)
    p.add_argument("--root", required=True)
    p.add_argument("--arm", action="append", default=[], metavar="NAME=ANSWER.md")
    p.add_argument("--out", default="split-report.html")
    args = p.parse_args(argv)
    if not Path(args.key).is_file() or not Path(args.root).is_dir():
        print("error: missing key or repo root", file=sys.stderr)
        return 2
    arms = []
    for spec in args.arm:
        if "=" not in spec:
            print(f"error: --arm wants NAME=ANSWER.md, got {spec}", file=sys.stderr)
            return 2
        name, path = spec.split("=", 1)
        if not Path(path).is_file():
            print(f"error: no such answer: {path}", file=sys.stderr)
            return 2
        arms.append((name, path))
    page, summary = build_page(args.key, Path(args.root), arms)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(page, encoding="utf-8")
    print(f"wrote {args.out}: {summary['facts']} facts, " +
          ", ".join(f"{n} {c}/{summary['facts']}" for n, c in summary["arms"].items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
