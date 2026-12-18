#!/usr/bin/env python3
"""Run fork-merge, then record planned invariants that no verdict covered.

`fork-merge` only sees VERDICT-*.md, so an invariant that no verifier answered
cannot appear in its table. This wrapper runs the real merge command, keeps its
raw output as VERDICTS.md, and writes matrix.md with a Gap section computed
from INVARIANTS.md minus the invariants that appear in the verdicts.

The merge exits 1 when there is a conflict; that is expected here and is not an
error for this script.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
INV_RE = re.compile(r"^\s*-\s*(INV-\d+)\s*:", re.MULTILINE)
VOTE_RE = re.compile(r"^\s*(INV-\d+)\s*:\s*(?:PASS|FAIL|UNVERIFIED)\b", re.MULTILINE)


def main() -> int:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "resident.py"), "fork-merge", "--dir", str(HERE)],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    if proc.returncode not in (0, 1):
        sys.stderr.write(proc.stderr)
        return proc.returncode
    merged = (HERE / "VERDICTS.md").read_text(encoding="utf-8")
    planned = INV_RE.findall((HERE / "INVARIANTS.md").read_text(encoding="utf-8"))
    covered: set[str] = set()
    for path in sorted(HERE.glob("VERDICT-*.md")):
        covered.update(m.group(1) for m in VOTE_RE.finditer(path.read_text(encoding="utf-8")))
    gap = [inv for inv in planned if inv not in covered]

    lines = [merged.rstrip(), "", "## Gap", ""]
    if gap:
        for inv in gap:
            lines.append(
                f"- {inv}: no verifier returned a verdict -- planned in `INVARIANTS.md`, "
                "absent from every `VERDICT-*.md`."
            )
    else:
        lines.append("- none: every planned invariant has at least one verdict.")
    (HERE / "matrix.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"fork-merge exited {proc.returncode}; wrote matrix.md with {len(gap)} gap(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
