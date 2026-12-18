#!/usr/bin/env python3
"""Clone the checkouts pinned in checkouts.lock so `make judge` checks everything.

    make fetch-checkouts        # network required
    python3 scripts/fetch_checkouts.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "checkouts.lock"


def parse(lock: Path = LOCK) -> list[tuple[str, str, str, str]]:
    rows = []
    for line in lock.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, url, sha, dest = line.split()
        rows.append((name, url, sha, dest))
    return rows


def main() -> int:
    for name, url, sha, dest in parse():
        d = ROOT / dest
        if not (d / ".git").exists():
            d.parent.mkdir(parents=True, exist_ok=True)
            print(f"cloning {name} -> {dest}")
            subprocess.run(["git", "clone", "-q", url, str(d)], check=True)
        subprocess.run(["git", "-C", str(d), "fetch", "-q", "origin"], check=False)
        proc = subprocess.run(["git", "-C", str(d), "checkout", "-q", sha], capture_output=True, text=True)
        if proc.returncode != 0:
            print(f"error: {name}: cannot check out {sha}: {proc.stderr.strip()}", file=sys.stderr)
            return 1
        print(f"{name}: {dest} at {sha[:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
