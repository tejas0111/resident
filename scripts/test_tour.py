#!/usr/bin/env python3
"""Tests for tour.py. Stdlib only: python3 scripts/test_tour.py

Every test writes its artifacts to a temporary directory; nothing is written
inside the repository.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True  # never leave __pycache__ in the repository

HERE = Path(__file__).resolve().parent
REPO = HERE.parent


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tour = _load("tour", "tour.py")

SUMMARY_RE = re.compile(r"^(\d+)/(\d+) stages passed in \d+(?:\.\d+)?s$", re.MULTILINE)
ARTIFACTS = (
    "manifest/manifest.json",
    "pack/pack.md",
    "pack/receipt.json",
    "map/REPO_MAP.md",
    "zone/zone.txt",
    "check/checkpoint.md",
    "fork/FORK.json",
    "fork-plan/verifier-01.md",
    "fork-plan/verifier-02.md",
    "drift/drift.txt",
    "seam/seam.txt",
    "verify/verify.txt",
    "report/report.md",
    "dose/dose.json",
)


class TourInProcessTests(unittest.TestCase):
    def test_every_stage_passes_and_writes_artifacts(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "tour"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = tour.run_tour(out)
            text = buf.getvalue()
            self.assertEqual(code, 0, text)
            m = SUMMARY_RE.search(text)
            self.assertIsNotNone(m, text)
            self.assertEqual(m.group(1), m.group(2))
            self.assertEqual(int(m.group(2)), len(tour.STAGES))
            self.assertEqual(len(tour.STAGES), 13)
            for name in ARTIFACTS:
                self.assertTrue((out / name).is_file(), name)
            self.assertEqual(len(list((out / "split").glob("part-*.txt"))), 2)
            self.assertEqual(text.count("[PASS]"), 13)
            self.assertNotIn("[FAIL]", text)

    def test_second_run_starts_fresh(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "tour"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tour.run_tour(out), 0)
            stale = out / "stale.txt"
            stale.write_text("left over\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tour.run_tour(out), 0)
            self.assertFalse(stale.exists(), "a fresh run must wipe the previous artifacts")


class TourCliTests(unittest.TestCase):
    def test_cli_exits_zero_and_prints_the_summary(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            proc = subprocess.run(
                [sys.executable, str(HERE / "tour.py"), "--out", str(out)],
                cwd=str(REPO),
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            m = SUMMARY_RE.search(proc.stdout)
            self.assertIsNotNone(m, proc.stdout)
            self.assertEqual(m.group(1), m.group(2))
            self.assertTrue((out / "manifest/manifest.json").is_file())
            self.assertTrue((out / "dose/dose.json").is_file())

    def test_refuses_to_write_inside_the_repository(self):
        target = REPO / "tour-should-never-exist"
        proc = subprocess.run(
            [sys.executable, str(HERE / "tour.py"), "--out", str(target)],
            cwd=str(REPO),
            capture_output=True,
            text=True,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
        )
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("refusing to write artifacts inside the repository", proc.stderr)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
