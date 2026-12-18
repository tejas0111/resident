#!/usr/bin/env python3
"""Seam test: how much of a whole-repo answer is unseeable from any proper slice?

Every claim in an answer cites evidence files. If a claim needs two files and the
repo is cut into N parts, the claim is invisible unless one part holds both. A
negative or exhaustive claim ("only caller", "every 429 path") quantifies over the
artifact, so it is unprovable from any proper slice by construction -- retrieval is
just the extreme of this family.

    python3 scripts/seam_test.py --answer ANSWER.md --root /path/to/repo --parts 2,4,8
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import resident  # noqa: E402

EXHAUSTIVE = re.compile(
    r"\b(only|every|all|no other|none|never|unique|exactly|always|nowhere|0 mismatches)\b",
    re.IGNORECASE,
)


def units(answer: str, unit: str = "paragraph") -> list[str]:
    """Claim-bearing units: paragraphs (default) or single lines."""
    if unit == "line":
        return [ln for ln in answer.splitlines() if ln.strip()]
    blocks, cur = [], []
    for ln in answer.splitlines():
        if ln.strip():
            cur.append(ln)
        elif cur:
            blocks.append("\n".join(cur))
            cur = []
    if cur:
        blocks.append("\n".join(cur))
    return blocks


def classify(text: str, root: Path) -> dict | None:
    """Evidence files for one unit, plus its visibility class."""
    files: list[str] = []
    for m in resident.CITE_RE.finditer(text):
        rel = m.group(1).lstrip("./")
        if rel not in files and (root / rel).is_file():
            files.append(rel)
    if not files:
        return None
    exhaustive = bool(EXHAUSTIVE.search(text)) and "inference" not in text.lower()
    kind = "exhaustive" if exhaustive else ("cross" if len(files) > 1 else "single")
    return {"kind": kind, "files": files, "excerpt": " ".join(text.split())[:110]}


def balanced_parts(root: Path, n: int) -> list[set[str]]:
    files, _ = resident.collect_files(root)
    bins, _ = resident.split_files(files, n)
    return [{f.path for f in b} for b in bins]


def directory_parts(root: Path, n: int) -> list[set[str]]:
    """Greedy directory grouping by token weight: keeps a module in one part."""
    files, _ = resident.collect_files(root)
    groups: dict[str, int] = {}
    members: dict[str, list[str]] = {}
    for f in files:
        top = f.path.split("/", 1)[0] if "/" in f.path else "."
        groups[top] = groups.get(top, 0) + f.tokens
        members.setdefault(top, []).append(f.path)
    order = sorted(groups, key=groups.get, reverse=True)
    parts: list[set[str]] = [set() for _ in range(n)]
    loads = [0] * n
    for d in order:
        i = loads.index(min(loads))
        parts[i].update(members[d])
        loads[i] += groups[d]
    return parts


def dependency_parts(root: Path, n: int) -> list[set[str]]:
    """Balanced prefixes of the suggested load order (manifests first, tests last)."""
    files, _ = resident.collect_files(root)
    ordered = resident.suggest_load_order(files)
    total = sum(f.tokens for f in ordered) or 1
    parts: list[set[str]] = [set() for _ in range(n)]
    running = 0
    for f in ordered:
        i = min(n - 1, running * n // total)
        parts[i].add(f.path)
        running += f.tokens
    return parts


STRATEGIES = {"balanced": balanced_parts, "directory": directory_parts, "dependency": dependency_parts}


def evaluate(claims: list[dict], parts: list[set[str]]) -> dict:
    visible = [c for c in claims if any(set(c["files"]) <= p for p in parts)]
    cross = [c for c in claims if c["kind"] == "cross"]
    straddled = [c for c in cross if not any(set(c["files"]) <= p for p in parts)]
    exh = [c for c in claims if c["kind"] == "exhaustive"]
    # "only / every / no other" quantifies over the whole artifact: no proper slice
    # can prove it, even if the cited files happen to sit in one part.
    exh_unprovable = exh if len(parts) > 1 else []
    return {
        "parts": len(parts),
        "claims": len(claims),
        "visible": len(visible),
        "straddled_cross": len(straddled),
        "exhaustive": len(exh),
        "exhaustive_unprovable": len(exh_unprovable),
        "examples": [c["excerpt"] for c in straddled[:5]],
        "part_tokens": None,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="seam_test", description=__doc__.splitlines()[0])
    p.add_argument("--answer", required=True)
    p.add_argument("--root", required=True)
    p.add_argument("--parts", default="2,4,8", help="comma-separated part counts")
    p.add_argument("--unit", choices=["paragraph", "line"], default="paragraph")
    p.add_argument("--json", action="store_true")
    p.add_argument("--out", help="write JSON here")
    args = p.parse_args(argv)

    root = Path(args.root).resolve()
    answer_path = Path(args.answer)
    if not root.is_dir() or not answer_path.is_file():
        print("error: missing answer file or repo root", file=sys.stderr)
        return 2
    answer = answer_path.read_text(encoding="utf-8", errors="replace")
    claims = [c for c in (classify(u, root) for u in units(answer, args.unit)) if c]
    counts = {k: sum(1 for c in claims if c["kind"] == k) for k in ("single", "cross", "exhaustive")}

    results = []
    for n in [int(x) for x in args.parts.split(",") if x.strip()]:
        for name, builder in STRATEGIES.items():
            if n > len({f for c in claims for f in c["files"]}):
                continue
            row = evaluate(claims, builder(root, n))
            row["strategy"] = name
            results.append(row)

    payload = {"answer": str(answer_path), "root": str(root), "unit": args.unit,
               "claims": len(claims), "classes": counts, "results": results}
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"seam test: {len(claims)} claims from {answer_path.name} "
          f"(single {counts['single']}, cross {counts['cross']}, exhaustive {counts['exhaustive']})")
    print(f"{'parts':>5}  {'strategy':<10}  {'visible':>7}  {'straddled':>9}  {'exh-uns provable':>14}")
    for r in results:
        print(f"{r['parts']:>5}  {r['strategy']:<10}  {r['visible']:>3}/{r['claims']:<3}  "
              f"{r['straddled_cross']:>9}  {r['exhaustive_unprovable']:>6}/{r['exhaustive']:<6}")
    examples = next((r["examples"] for r in results if r["parts"] == 4 and r["strategy"] == "balanced"), [])
    if examples:
        print("\nstraddled at 4-way balanced (examples):")
        for e in examples:
            print(f"  - {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
