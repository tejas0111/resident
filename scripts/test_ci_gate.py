#!/usr/bin/env python3
"""Tests for ci_gate.py. Stdlib only: python3 scripts/test_ci_gate.py"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATE = HERE / "ci_gate.py"


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True)


@unittest.skipUnless(shutil.which("git"), "git is required")
class GateTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.root = self.tmp / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "gate@example.com")
        git(self.root, "config", "user.name", "Gate Test")
        (self.root / "README.md").write_text("# demo\n", encoding="utf-8")
        (self.root / "small.py").write_text("x = 1\n", encoding="utf-8")
        (self.root / "big.py").write_text("y = 1\n" * 1000, encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "initial")

    def tearDown(self):
        self._td.cleanup()

    def gate(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(GATE), str(self.root), "--task", "find the bug", *args],
            capture_output=True, text=True,
        )

    def dirty(self) -> None:
        with (self.root / "big.py").open("a", encoding="utf-8") as fh:
            fh.write("z = 2\n" * 100)

    def test_large_repo_fails_a_small_budget(self):
        self.dirty()
        proc = self.gate("--budgets", "1k", "--window", "4000000")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("big.py", proc.stdout)

    def test_warn_turns_failure_into_zero(self):
        self.dirty()
        proc = self.gate("--budgets", "1k", "--window", "4000000", "--warn")
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_clean_repo_with_room_passes(self):
        proc = self.gate("--budgets", "1m", "--window", "4000000")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_summary_names_the_changed_file_outside(self):
        self.dirty()
        summary = self.tmp / "summary.md"
        proc = self.gate("--budgets", "1k", "--changed-only", "--summary", str(summary))
        self.assertEqual(proc.returncode, 1, proc.stderr)
        text = summary.read_text(encoding="utf-8")
        self.assertIn("## Context budget gate", text)
        self.assertIn("| Budget | Files | ~Tokens (estimate) | Coverage |", text)
        self.assertIn("### Changed files outside the budget", text)
        self.assertIn("big.py", text)

    def test_summary_defaults_to_github_step_summary(self):
        self.dirty()
        summary = self.tmp / "step_summary.md"
        env = dict(os.environ, GITHUB_STEP_SUMMARY=str(summary))
        proc = subprocess.run(
            [sys.executable, str(GATE), str(self.root), "--task", "q", "--budgets", "1k"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("big.py", summary.read_text(encoding="utf-8"))

    def test_json_is_machine_readable(self):
        self.dirty()
        proc = self.gate("--budgets", "1k", "--changed-only", "--json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["budgets"][0]["budget"], 1000)
        self.assertIn("big.py", payload["budgets"][0]["changed_outside"])
        self.assertTrue(payload["failed"])
        self.assertIn("estimate", payload["note"])

    def test_window_check_fails_when_repo_is_larger(self):
        proc = self.gate("--budgets", "1m", "--window", "100")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("window", proc.stdout.lower())

    def test_bad_budget_is_usage_error(self):
        proc = self.gate("--budgets", "two hundred")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("bad budget", proc.stderr)

    def test_missing_task_is_usage_error(self):
        proc = subprocess.run([sys.executable, str(GATE), str(self.root)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
