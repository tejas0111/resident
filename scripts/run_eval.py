#!/usr/bin/env python3
"""run_eval.py -- build the three evaluation prompts and report what each one sees.

Conditions:
  resident       whole working set, one request
  resident-200k  whole set capped at a 200k budget (what a short window can hold)
  rag-topk       lexical top-k chunks for the task

This script builds prompts and coverage stats; it does not call a model. Send one with:
  python3 scripts/resident.py call --prompt runs/resident/prompt.md

Usage:
  python3 scripts/run_eval.py --repo /path/to/repo --task tasks/T1.md
  python3 scripts/run_eval.py --repo ... --task ... --condition rag-topk --out runs
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

import resident

STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "into", "when", "where",
    "which", "what", "why", "how", "does", "did", "are", "was", "were", "has",
    "have", "had", "not", "but", "you", "your", "all", "any", "can", "could",
    "should", "would", "will", "there", "their", "them", "then", "than", "every",
    "each", "only", "also", "just", "more", "most", "some", "such", "use", "used",
    "using", "one", "two", "out", "its", "is", "of", "to", "in", "on", "at",
    "by", "or", "as", "an", "be", "if", "we", "our", "it",
}


def tokenize(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in STOPWORDS]


def make_chunks(root: Path, files: list[resident.FileInfo], max_lines: int = 120) -> list[dict]:
    """Split files into line blocks so retrieval returns something a short-context loop could use."""
    chunks: list[dict] = []
    for f in files:
        try:
            text = (root / f.path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines = text.splitlines()
        for start in range(0, len(lines), max_lines):
            block = "\n".join(lines[start : start + max_lines])
            if not block.strip():
                continue
            chunks.append(
                {
                    "path": f.path,
                    "start": start + 1,
                    "end": min(start + max_lines, len(lines)),
                    "text": block,
                    "tokens": resident.estimate_tokens(block),
                }
            )
    return chunks


def rank_chunks(chunks: list[dict], query: str, k: int = 10) -> list[dict]:
    """Lexical baseline: tf with an idf-ish weight, plus a path-match bonus. Deterministic."""
    terms = sorted(set(tokenize(query)))
    counts = [Counter(tokenize(c["text"])) for c in chunks]
    df = Counter()
    for tf in counts:
        for t in terms:
            if tf[t]:
                df[t] += 1
    n = len(chunks)
    scored: list[tuple[float, dict]] = []
    for c, tf in zip(chunks, counts):
        path = c["path"].lower()
        score = 0.0
        for t in terms:
            if tf[t]:
                score += tf[t] * (1.0 + math.log((n + 1) / (df[t] + 1)))
            if t in path:
                score += 2.0
        if score > 0:
            scored.append((score, c))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["path"], pair[1]["start"]))
    return [c for _, c in scored[:k]]


def iterative_retrieve(chunks: list[dict], query: str, k: int = 10, budget: int = 0, rounds: int = 40) -> list[dict]:
    """Iterative retrieval: each round ranks unseen chunks against the task plus what
    was already selected, until the budget is spent or nothing is left.

    This is the deterministic stand-in for a retrieval agent that keeps asking for
    more: same retriever, feedback from its own picks, fixed budget.
    """
    picked: list[dict] = []
    seen: set[tuple[str, int]] = set()
    spent = 0
    context = query
    for _ in range(rounds):
        remaining = [c for c in chunks if (c["path"], c["start"]) not in seen]
        if not remaining:
            break
        ranked = rank_chunks(remaining, context, k)
        if not ranked:
            break
        added = 0
        for c in ranked:
            if budget and spent + c["tokens"] > budget:
                continue
            picked.append(c)
            seen.add((c["path"], c["start"]))
            spent += c["tokens"]
            added += 1
            if budget and spent >= budget * 0.98:
                break
        if not added:
            break
        context = query + "\n" + "\n".join(c["text"] for c in picked[-k:])
    return picked


def coverage(selected_tokens: int, total_tokens: int) -> float:
    return selected_tokens / total_tokens if total_tokens else 0.0


def render_chunks(chunks: list[dict], task: str, stats: str) -> str:
    out = [
        "# Eval request (rag-topk)",
        "",
        "## Mission",
        "",
        task.strip(),
        "",
        "## Working set",
        "",
        stats,
        "",
        "## Retrieved context",
        "",
    ]
    for c in chunks:
        fence = resident._fence(c["text"])
        lang = resident._lang(Path(c["path"]).suffix)
        out += [f"### `{c['path']}:{c['start']}-{c['end']}`", "", fence + lang, c["text"].rstrip("\n"), fence, ""]
    out += resident.OUTPUT_CONTRACT
    return "\n".join(out)


def build_resident(root: Path, files: list[resident.FileInfo], task: str, window: int, budget: int = 0):
    prompt, included, _ = resident.build_pack(root, files, task, window, max_total_tokens=budget)
    return prompt, included, sum(f.tokens for f in included)


def cap_budget(chunks: list[dict], budget: int) -> list[dict]:
    """Keep the ranked chunks that fit the budget; skip the ones that do not."""
    if not budget:
        return chunks
    kept, used = [], 0
    for c in chunks:
        if used + c["tokens"] > budget:
            continue
        kept.append(c)
        used += c["tokens"]
    return kept


def build_rag(root: Path, files: list[resident.FileInfo], task: str, k: int, budget: int = 0):
    chunks = make_chunks(root, files)
    picked = cap_budget(rank_chunks(chunks, task, k), budget)
    total = sum(f.tokens for f in files)
    tokens = sum(c["tokens"] for c in picked)
    stats = (
        f"- {len(picked)} chunks from {len({c['path'] for c in picked})} files, "
        f"~{resident.fmt_tokens(tokens)} tokens ({coverage(tokens, total) * 100:.1f}% of the repo)"
    )
    return render_chunks(picked, task, stats), picked, tokens


def build_rag_iter(root: Path, files: list[resident.FileInfo], task: str, k: int, budget: int):
    chunks = make_chunks(root, files)
    picked = iterative_retrieve(chunks, task, k=k, budget=budget)
    total = sum(f.tokens for f in files)
    tokens = sum(c["tokens"] for c in picked)
    rounds = max(1, math.ceil(len(picked) / max(1, k)))
    stats = (
        f"- {len(picked)} chunks from {len({c['path'] for c in picked})} files over {rounds} rounds, "
        f"~{resident.fmt_tokens(tokens)} tokens ({coverage(tokens, total) * 100:.1f}% of the repo, budget {resident.fmt_tokens(budget) if budget else 'none'})"
    )
    return render_chunks(picked, task, stats), picked, tokens


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="run_eval", description="Build eval prompts and coverage stats.")
    p.add_argument("--repo", default=".", help="repository to pack (default: .)")
    p.add_argument("--task", required=True, help="task file (markdown or text)")
    p.add_argument("--condition", choices=["resident", "resident-200k", "rag-topk", "rag-iter", "all"], default="all")
    p.add_argument("--out", default="runs", help="output directory (default: runs)")
    p.add_argument("--window", type=int, default=resident.WINDOW_DEFAULT)
    p.add_argument("--budget", type=int, default=200_000, help="token budget for resident-200k and rag-iter")
    p.add_argument("--k", type=int, default=10, help="chunks for rag-topk")
    p.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    args = p.parse_args(argv)

    root = Path(args.repo)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    task_path = Path(args.task)
    if not task_path.is_file():
        print(f"error: no such file: {task_path}", file=sys.stderr)
        return 2
    task = task_path.read_text(encoding="utf-8")
    files, _ = resident.collect_files(root, args.exclude)
    if not files:
        print("error: no text files found", file=sys.stderr)
        return 2
    total = sum(f.tokens for f in files)

    builders = {
        "resident": lambda: build_resident(root, files, task, args.window),
        "resident-200k": lambda: build_resident(root, files, task, args.budget, budget=args.budget),
        "rag-topk": lambda: build_rag(root, files, task, args.k, args.budget),
        "rag-iter": lambda: build_rag_iter(root, files, task, args.k, args.budget),
    }
    names = list(builders) if args.condition == "all" else [args.condition]

    rows = []
    for name in names:
        prompt, selected, tokens = builders[name]()
        out_dir = Path(args.out) / name
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "prompt.md").write_text(prompt, encoding="utf-8")
        if name.startswith("rag"):
            file_count = len({c["path"] for c in selected})
        else:
            file_count = len(selected)
        meta = {
            "condition": name,
            "repo": str(root.resolve()),
            "task": str(Path(args.task).resolve()),
            "files_visible": file_count,
            "selected_tokens": tokens,
            "repo_tokens": total,
            "coverage": round(coverage(tokens, total), 4),
        }
        (out_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        rows.append((name, file_count, tokens, meta["coverage"]))

    width = max(len(r[0]) for r in rows)
    print(f"{'condition'.ljust(width)}  files  tokens  coverage")
    for name, n, tokens, cov in rows:
        print(f"{name.ljust(width)}  {n:5d}  {resident.fmt_tokens(tokens):>6}  {cov * 100:6.1f}%")
    print(f"\nrepo: {len(files)} files, ~{resident.fmt_tokens(total)} tokens -> {args.out}/", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
