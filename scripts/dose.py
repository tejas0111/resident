#!/usr/bin/env python3
"""Dose: how much context does one task need?

Builds the same dependency-ordered working set at several budgets, then either plans
them (`--dry-run`), reports what each budget can even see (no key), or sends one request
per budget through `resident.py call` and scores every answer against a sealed key.

    resident.py dose ROOT --task TASK.md --dry-run
    resident.py dose ROOT --task TASK.md
    resident.py dose ROOT --task TASK.md --key key.md --budgets 100k,200k,400k,whole
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import resident  # noqa: E402
import score_run  # noqa: E402

DEFAULT_BUDGETS = "100k,200k,400k,700k,whole"
PRICE = 0.10  # USD per million input tokens, list price


def parse_budget(text: str, total: int) -> int:
    s = text.strip().lower()
    if s in ("whole", "all", "full"):
        return total
    mult = {"k": 1_000, "m": 1_000_000}.get(s[-1:], 1)
    num = s[:-1] if s[-1:] in ("k", "m") else s
    return int(float(num) * mult)


def knee(points: list[tuple[int, int]], whole: int) -> int | None:
    """Smallest budget whose strict recall is within one fact of the whole-repo recall.

    points: (budget, covered), ordered by budget. whole: the whole-repo covered count.
    Returns None when no tested budget comes within one fact.
    """
    for budget, covered in points:
        if covered >= whole - 1:
            return budget
    return None


def plan(root: Path, task: str, budgets: list[int], window: int) -> list[dict]:
    files, _ = resident.collect_files(root)
    total = sum(f.tokens for f in files)
    rows = []
    for b in budgets:
        prompt, included, _ = resident.build_pack(root, files, task, window, max_total_tokens=b)
        toks = sum(f.tokens for f in included)
        rows.append({
            "budget": b,
            "files": len(included),
            "tokens": toks,
            "coverage": round(toks / total * 100, 1) if total else 0.0,
            "est_input_tokens": resident.estimate_tokens(prompt),
            "est_cost_usd": round(resident.estimate_tokens(prompt) / 1_000_000 * PRICE, 3),
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "prompt": prompt,
        })
    return rows


def render(rows: list[dict], key: str | None, scores: dict[int, dict] | None = None) -> str:
    out = [
        "# Dose report", "",
        "| Budget | Files | ~Tokens | Coverage | Est. input | Est. cost |" + (" Strict | Lexical |" if key else ""),
        "| --- | --- | --- | --- | --- | --- |" + (" --- | --- |" if key else ""),
    ]
    for r in rows:
        line = (f"| {resident.fmt_tokens(r['budget'])} | {r['files']} | {resident.fmt_tokens(r['tokens'])} | "
                f"{r['coverage']}% | {resident.fmt_tokens(r['est_input_tokens'])} | ${r['est_cost_usd']:.3f} |")
        if key:
            s = (scores or {}).get(r["budget"], {})
            line += f" {s.get('strict', '-')} | {s.get('lexical', '-')} |"
        out.append(line)
    if key and scores:
        whole = scores.get(max(scores), {}).get("strict_covered", 0) if scores else 0
        pts = [(r["budget"], scores.get(r["budget"], {}).get("strict_covered", 0)) for r in rows]
        k = knee(pts, whole)
        out += ["", f"Knee: {resident.fmt_tokens(k) if k else 'no knee in tested budgets.'}"]
    else:
        cost = sum(r["est_cost_usd"] for r in rows)
        last = rows[-1]
        out += [
            "",
            f"Would run {len(rows)} budgets over up to {last['files']} files "
            f"({resident.fmt_tokens(last['tokens'])} tokens); estimated input cost ${cost:.3f} "
            "at $0.10 per million input tokens.",
            "Without --key this measures what each budget can see (coverage), not recall.",
        ]
    return "\n".join(out)


def render_html(rows: list[dict], summary: dict) -> str:
    body = "".join(
        f"<tr><td>{resident.fmt_tokens(r['budget'])}</td><td>{r['files']}</td><td>{r['tokens']:,}</td>"
        f"<td>{r['coverage']}%</td><td>${r['est_cost_usd']:.3f}</td><td>{r.get('strict', '-')}</td><td>{r.get('lexical', '-')}</td></tr>"
        for r in rows
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Resident dose</title>
<style>body{{font:15px/1.5 ui-monospace,monospace;max-width:60rem;margin:3rem auto;background:#0b0c0d;color:#ece9df}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #333;padding:.35rem .6rem;text-align:left}}
th{{background:#1a1b1c}}code{{color:#ffe237}}</style></head><body>
<h1>Dose: what each context budget can see</h1>
<p><code>{html.escape(summary.get('root', ''))}</code> · {summary.get('files', 0)} files · ~{summary.get('tokens', 0):,} tokens · knee: {html.escape(str(summary.get('knee', 'not measured')))}</p>
<table><tr><th>Budget</th><th>Files</th><th>Tokens</th><th>Coverage</th><th>Est. cost</th><th>Strict</th><th>Lexical</th></tr>{body}</table>
<p>Strict is a lower bound (a verbatim quote grounded in the cited file); lexical is an upper bound. Token counts are estimates; provider usage is the real number when a run is live.</p>
</body></html>"""


def call_arm(prompt_path: Path, out_dir: Path) -> int:
    """Send one arm through the existing `call` path and save the answer + provider usage."""
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [sys.executable, str(HERE / "resident.py"), "call", "--prompt", str(prompt_path),
         "--usage-out", str(out_dir / "usage.json")],
        capture_output=True, text=True,
    )
    (out_dir / "answer.md").write_text(proc.stdout, encoding="utf-8")
    if proc.returncode != 0:
        print(proc.stderr.strip()[-300:], file=sys.stderr)
    return proc.returncode


def check_seal(key: Path, seal: Path) -> str | None:
    """None when the key bytes match the seal, otherwise a one-line reason to refuse."""
    if not key.is_file():
        return f"no such key file: {key}"
    if not seal.is_file():
        return f"no such seal file: {seal}"
    try:
        data = json.loads(seal.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return f"cannot read seal {seal}: {exc}"
    sealed = data.get("key_sha256")
    if not sealed:
        return f"seal {seal} has no key_sha256"
    digest = hashlib.sha256(key.read_bytes()).hexdigest()
    if digest != sealed:
        return (f"key {key} is {digest}, sealed {sealed} -- refusing to score: "
                "the key changed after it was sealed")
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dose", description=__doc__.splitlines()[0])
    p.add_argument("root")
    p.add_argument("--task", default="", help="task file (or text)")
    p.add_argument("--key", help="sealed answer key: enables recall and the knee")
    p.add_argument("--seal", help="seal for --key: refuse to score if the key changed after sealing")
    p.add_argument("--budgets", default=DEFAULT_BUDGETS)
    p.add_argument("--window", type=int, default=resident.WINDOW_DEFAULT)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--out", default="dose-out")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)

    if a.seal and not a.key:
        print("error: --seal needs --key", file=sys.stderr)
        return 2
    if a.key and a.seal:
        problem = check_seal(Path(a.key), Path(a.seal))
        if problem:
            print(f"error: {problem}", file=sys.stderr)
            return 2

    root = Path(a.root)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    task = ""
    if a.task:
        tp = Path(a.task)
        task = tp.read_text(encoding="utf-8") if tp.is_file() else a.task
    files, _ = resident.collect_files(root)
    total = sum(f.tokens for f in files)
    budgets = sorted({parse_budget(x, total) for x in a.budgets.split(",") if x.strip()})
    rows = plan(root, task, budgets, a.window)

    scores: dict[int, dict] = {}
    if a.key and not a.dry_run:
        key_path = Path(a.key)
        if not key_path.is_file():
            print(f"error: no such file: {key_path}", file=sys.stderr)
            return 2
        key_text = key_path.read_text(encoding="utf-8")
        facts = score_run.parse_key(key_text)
        out = Path(a.out)
        for r in rows:
            arm = out / f"budget-{r['budget']}"
            pp = arm / "prompt.md"
            pp.parent.mkdir(parents=True, exist_ok=True)
            pp.write_text(r["prompt"], encoding="utf-8")
            if call_arm(pp, arm) != 0:
                continue
            answer = (arm / "answer.md").read_text(encoding="utf-8", errors="replace")
            lex = score_run.score(facts, answer)
            strict = score_run.score_strict(facts, answer, root)
            r["strict"] = f"{sum(1 for x in strict if x['status'] == 'COVERED')}/{len(facts)}"
            r["lexical"] = f"{sum(1 for x in lex if x['status'] == 'COVERED')}/{len(facts)}"
            scores[r["budget"]] = {
                "strict": r["strict"], "lexical": r["lexical"],
                "strict_covered": sum(1 for x in strict if x["status"] == "COVERED"),
            }

    for r in rows:
        r.pop("prompt", None)
    whole_cov = scores.get(max(scores), {}).get("strict_covered", 0) if scores else 0
    summary = {"root": str(root.resolve()), "files": len(files), "tokens": total,
               "knee": knee([(r["budget"], scores.get(r["budget"], {}).get("strict_covered", 0)) for r in rows], whole_cov) if scores else None,
               "rows": rows}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "dose.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (out / "dose.html").write_text(render_html(rows, summary), encoding="utf-8")
    print(json.dumps(summary, indent=2) if a.json else render(rows, a.key, scores))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
