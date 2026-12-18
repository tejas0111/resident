#!/usr/bin/env python3
"""Tests for the committed verifier-fork example in examples/forks.

Run: python3 scripts/test_forks_example.py
"""

from __future__ import annotations

import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORKS = ROOT / "examples" / "forks"
ROLE_MARKER = "## Your role in this fork:"
VOTE_RE = re.compile(r"^\s*(INV-\d+)\s*:\s*(PASS|FAIL|UNVERIFIED)\b", re.MULTILINE)
PLANNED_RE = re.compile(r"^\s*-\s*(INV-\d+)\s*:", re.MULTILINE)


def verdict_votes() -> dict[str, set[str]]:
    votes: dict[str, set[str]] = {}
    for path in sorted(FORKS.glob("VERDICT-*.md")):
        for match in VOTE_RE.finditer(path.read_text(encoding="utf-8")):
            votes.setdefault(match.group(1), set()).add(match.group(2))
    return votes


def matrix_rows() -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    matrix = (FORKS / "matrix.md").read_text(encoding="utf-8")
    for line in matrix.splitlines():
        if line.startswith("| INV-"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            rows[cells[0]] = cells[1:]
    return rows


class ForkExampleTests(unittest.TestCase):
    def test_forks_share_the_prefix_hash_recorded_in_fork_json(self) -> None:
        receipt = json.loads((FORKS / "FORK.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["schema"], "resident-fork-v1")
        self.assertEqual(len(receipt["forks"]), 3)
        prefixes = []
        for name in receipt["forks"]:
            body = (FORKS / name).read_text(encoding="utf-8")
            self.assertIn(ROLE_MARKER, body)
            self.assertEqual(body.count(ROLE_MARKER), 1)
            prefixes.append(body.split(ROLE_MARKER, 1)[0])
        self.assertEqual(len(set(prefixes)), 1, "the fork prompts do not share one byte-identical prefix")
        self.assertEqual(
            hashlib.sha256(prefixes[0].encode()).hexdigest(),
            receipt["prefix_sha256"],
            "FORK.json records a different prefix hash than the prompts have",
        )

    def test_matrix_has_one_confirmed_one_conflict_and_one_gap(self) -> None:
        rows = matrix_rows()
        statuses = [cells[-1] for cells in rows.values()]
        self.assertEqual(statuses.count("AGREED"), 1, f"expected one confirmed row, got {rows}")
        self.assertEqual(statuses.count("CONFLICT"), 1, f"expected one conflict, got {rows}")

        confirmed = next(inv for inv, cells in rows.items() if cells[-1] == "AGREED")
        self.assertTrue(all(cell == "PASS" for cell in rows[confirmed][:-1]), rows[confirmed])

        conflict = next(inv for inv, cells in rows.items() if cells[-1] == "CONFLICT")
        votes = {cell for cell in rows[conflict][:-1] if cell != "-"}
        self.assertGreaterEqual(len(votes), 2, f"{conflict} does not record a real disagreement")
        self.assertIn("PASS", votes)
        self.assertIn("FAIL", votes)

        planned = PLANNED_RE.findall((FORKS / "INVARIANTS.md").read_text(encoding="utf-8"))
        covered = verdict_votes()
        gaps = [inv for inv in planned if inv not in covered]
        self.assertEqual(len(gaps), 1, f"expected exactly one uncovered invariant, got {gaps}")
        matrix = (FORKS / "matrix.md").read_text(encoding="utf-8")
        self.assertIn(f"- {gaps[0]}:", matrix, "the gap is not recorded in matrix.md")
        self.assertNotIn(gaps[0], rows, "a truly uncovered invariant must not have a merge row")


if __name__ == "__main__":
    unittest.main()
