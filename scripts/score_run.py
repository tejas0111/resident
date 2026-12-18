#!/usr/bin/env python3
"""Score one run answer against a sealed key.

The key is written by hand from the target repo BEFORE the run and never sent to the
model. One fact per line:

  - FACT: <claim> | <required path>

A fact is COVERED when the answer cites the path and at least half of the claim's
content terms appear in the answer. Deterministic, no model involved.

Usage:
  python3 scripts/score_run.py --key keys/T1.md --answer runs/T1/answer.md
  python3 scripts/score_run.py --key keys/T1.md --answer runs/T1/answer.md --json

Exit code 0 on full recall, 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import resident

STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "into", "when", "where",
    "which", "what", "why", "how", "does", "did", "are", "was", "were", "has",
    "have", "had", "not", "but", "you", "your", "all", "any", "can", "could",
    "should", "would", "will", "there", "their", "them", "then", "than", "every",
    "each", "only", "also", "just", "more", "most", "some", "such", "use", "used",
    "using", "one", "two", "out", "its", "is", "of", "to", "in", "on", "at",
    "by", "or", "as", "an", "be", "if", "we", "our", "it", "same", "must",
}

FACT_RE = re.compile(r"\s*(?:[-*]\s*)?FACT:\s*(.+)\s*\|\s*(.+?)\s*$", re.IGNORECASE)


def content_terms(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9_]+", text.lower()) if len(w) > 3 and w not in STOPWORDS}


def parse_key(text: str) -> list[tuple[str, str]]:
    facts = []
    for line in text.splitlines():
        m = FACT_RE.match(line)
        if m:
            facts.append((m.group(1).strip(), m.group(2).strip()))
    return facts


def score(facts: list[tuple[str, str]], answer: str) -> list[dict]:
    low = answer.lower()
    rows = []
    for claim, path in facts:
        terms = content_terms(claim)
        path_cited = path.lower() in low
        hits = sum(1 for term in terms if term in low)
        ratio = hits / len(terms) if terms else 0.0
        if not path_cited:
            status = "PATH-MISSING"
        elif ratio >= 0.5:
            status = "COVERED"
        else:
            status = "WEAK"
        rows.append(
            {
                "claim": claim,
                "path": path,
                "status": status,
                "path_cited": path_cited,
                "term_ratio": round(ratio, 2),
            }
        )
    return rows


def score_strict(facts: list[tuple[str, str]], answer: str, root: Path) -> list[dict]:
    """Like score(), but a fact only counts when at least one verbatim quote for its
    cited path is grounded in the file. Replaces the lexical upper bound with a strict one."""
    grounded = {r["path"].lower() for r in resident.check_quotes(root, answer) if r["status"] == "ok"}
    low = answer.lower()
    rows = []
    for claim, path in facts:
        terms = content_terms(claim)
        path_cited = path.lower() in low
        hits = sum(1 for term in terms if term in low)
        ratio = hits / len(terms) if terms else 0.0
        has_quote = path.lower() in grounded
        if not path_cited:
            status = "PATH-MISSING"
        elif ratio < 0.5:
            status = "WEAK"
        elif not has_quote:
            status = "UNGROUNDED"
        else:
            status = "COVERED"
        rows.append(
            {
                "claim": claim,
                "path": path,
                "status": status,
                "path_cited": path_cited,
                "term_ratio": round(ratio, 2),
                "grounded_quote": has_quote,
            }
        )
    return rows


def _label(path: str) -> str:
    p = Path(path)
    return f"{p.parent.name}/{p.name}" if p.parent.name else p.name


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value: binomial test on the discordant pairs, p=0.5."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


def compare(rows_a: list[dict], rows_b: list[dict]) -> dict:
    """Paired per-fact comparison of two conditions scored against the same key."""
    pairs = [
        (ra["claim"], ra["status"] == "COVERED", rb["status"] == "COVERED")
        for ra, rb in zip(rows_a, rows_b)
    ]
    both = sum(1 for _, a, b in pairs if a and b)
    neither = sum(1 for _, a, b in pairs if not a and not b)
    a_only = sum(1 for _, a, b in pairs if a and not b)
    b_only = sum(1 for _, a, b in pairs if b and not a)
    return {
        "n": len(pairs),
        "covered_a": both + a_only,
        "covered_b": both + b_only,
        "both": both,
        "neither": neither,
        "a_only": a_only,
        "b_only": b_only,
        "p_exact": round(mcnemar_exact(a_only, b_only), 4),
        "pairs": pairs,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="score_run", description="Score an answer against a sealed key.")
    p.add_argument("--key", required=True, help="sealed key file (FACT lines)")
    p.add_argument("--answer", help="the run's answer")
    p.add_argument("--compare", nargs=2, metavar=("ANSWER_A", "ANSWER_B"), help="paired comparison of two answers")
    p.add_argument("--strict-quotes", action="store_true", help="only count facts with a grounded verbatim quote")
    p.add_argument("--root", default=".", help="target repo for quote grounding (strict mode)")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    if not Path(args.key).is_file():
        print(f"error: no such file: {args.key}", file=sys.stderr)
        return 2
    facts = parse_key(Path(args.key).read_text(encoding="utf-8"))
    if not facts:
        print("error: key has no '- FACT: <claim> | <path>' lines", file=sys.stderr)
        return 2

    def rows_for(path: str) -> list[dict]:
        text = Path(path).read_text(encoding="utf-8")
        return score_strict(facts, text, Path(args.root)) if args.strict_quotes else score(facts, text)

    for path in ([args.answer] if args.answer else []) + list(args.compare or []):
        if not Path(path).is_file():
            print(f"error: no such file: {path}", file=sys.stderr)
            return 2

    if args.compare:
        rows_a, rows_b = (rows_for(x) for x in args.compare)
        result = compare(rows_a, rows_b)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            names = [_label(x) for x in args.compare]
            print(f"paired comparison over {result['n']} facts")
            print(f"  {names[0]:38} {result['covered_a']}/{result['n']}")
            print(f"  {names[1]:38} {result['covered_b']}/{result['n']}")
            print(
                f"  both {result['both']}  neither {result['neither']}  "
                f"{names[0]}-only {result['a_only']}  {names[1]}-only {result['b_only']}"
            )
            print(f"  exact McNemar p = {result['p_exact']}")
        return 0

    if not args.answer:
        print("error: give --answer or --compare A B", file=sys.stderr)
        return 2
    rows = rows_for(args.answer)
    covered = sum(1 for r in rows if r["status"] == "COVERED")
    recall = covered / len(rows)

    if args.json:
        print(json.dumps({"recall": round(recall, 4), "covered": covered, "total": len(rows), "rows": rows}, indent=2))
    else:
        for r in rows:
            print(f"[{r['status']:12}] {r['path']}  {r['claim'][:72]}")
        print(f"\nrecall: {covered}/{len(rows)} = {recall * 100:.1f}%")
    return 0 if covered == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
