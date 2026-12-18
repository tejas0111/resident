#!/usr/bin/env python3
"""Null witness: a receipt for a negative claim, and a check that it catches a plant.

"There is no other caller of X" is a universal quantifier. This records the search that
would have found a counterexample -- the patterns, the aliases, the files read, the files
excluded -- so the absence is a checkable claim instead of an assertion. The unit test
plants a counterexample and requires the witness to find it.

    python3 scripts/null_witness.py --root REPO --claim "no other caller of Impl.verify"
    python3 scripts/null_witness.py --root REPO --claim "..." --json --out receipt.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import resident  # noqa: E402

STOP = {
    "the", "and", "for", "that", "this", "with", "from", "into", "when", "where", "which",
    "what", "why", "how", "does", "did", "are", "was", "were", "has", "have", "had", "not",
    "but", "you", "your", "all", "any", "can", "could", "should", "would", "will", "there",
    "their", "them", "then", "than", "every", "each", "only", "also", "just", "more", "most",
    "some", "such", "use", "used", "using", "one", "two", "out", "its", "is", "of", "to",
    "in", "on", "at", "by", "or", "as", "an", "be", "if", "we", "our", "it", "same", "must",
    "no", "other", "caller", "callers", "call", "calls", "place", "places", "none", "never",
    "accepts", "accepted", "stored", "stores", "validates", "validated", "checks", "checked",
}


def claim_patterns(claim: str) -> list[str]:
    """Identifiers worth searching for, with dotted names expanded both ways."""
    out: list[str] = []
    for raw in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", claim):
        parts = [p for p in raw.split(".") if p]
        for p in parts:
            if len(p) > 2 and p.lower() not in STOP and p not in out:
                out.append(p)
    return out


def witness(root: Path, claim: str, max_hits: int = 20) -> dict:
    root = Path(root).resolve()
    files, skipped = resident.collect_files(root)
    patterns = claim_patterns(claim)
    regexes = [(p, re.compile(rf"(?<![A-Za-z0-9_]){re.escape(p)}(?![A-Za-z0-9_])")) for p in patterns]
    hits: list[dict] = []
    for f in files:
        text = (root / f.path).read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), 1):
            for name, rx in regexes:
                if rx.search(line):
                    if len(hits) < max_hits:
                        hits.append({"path": f.path, "line": lineno, "pattern": name,
                                     "text": line.strip()[:120]})
                    break
    manifest = hashlib.sha256(
        "\n".join(f"{f.path}:{f.lines}:{f.tokens}" for f in files).encode()
    ).hexdigest()
    return {
        "claim": claim,
        "artifact_manifest_sha256": manifest,
        "patterns": patterns,
        "files_searched": len(files),
        "excluded": [{"path": p, "why": w} for p, w in skipped],
        "hits": hits,
        "verdict": "FOUND" if hits else "NOT_FOUND",
        "limit": "Heuristic: literal identifiers, aliases expanded by name only. A miss is "
                 "evidence of a search, not a proof of absence.",
    }


def render(rep: dict) -> str:
    out = [
        f"# Null witness: {rep['claim']}", "",
        f"- Verdict: **{rep['verdict']}**",
        f"- Artifact manifest sha256: `{rep['artifact_manifest_sha256'][:16]}`",
        f"- Patterns searched: {', '.join(f'`{p}`' for p in rep['patterns'])}",
        f"- Files searched: {rep['files_searched']} ({len(rep['excluded'])} excluded)",
    ]
    for e in rep["excluded"][:5]:
        out.append(f"  - excluded `{e['path']}` ({e['why']})")
    if rep["hits"]:
        out += ["", "| path:line | pattern | text |", "| --- | --- | --- |"]
        for h in rep["hits"]:
            out.append(f"| `{h['path']}:{h['line']}` | `{h['pattern']}` | {h['text'].replace('|', '/')} |")
    out += ["", f"_{rep['limit']}_"]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="null_witness", description=__doc__.splitlines()[0])
    p.add_argument("--root", required=True)
    p.add_argument("--claim", required=True)
    p.add_argument("--json", action="store_true")
    p.add_argument("--out")
    args = p.parse_args(argv)

    root = Path(args.root)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    rep = witness(root, args.claim)
    if args.out:
        Path(args.out).write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(rep, indent=2) if args.json else render(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
