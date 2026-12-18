#!/usr/bin/env python3
"""Tests for the seam test's HTML artifact."""

from __future__ import annotations

import contextlib
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import seam_test  # noqa: E402


class SeamHtmlTests(unittest.TestCase):
    def test_fhevm_answer_renders_expected_counts(self) -> None:
        answer = ROOT / "examples" / "run-T1-fhevm" / "answer.md"
        checkout = ROOT / ".checkouts" / "fhevm"
        if not checkout.is_dir():
            self.skipTest(f"missing checkout: {checkout}")

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "seam.html"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = seam_test.main(
                    [
                        "--answer", str(answer),
                        "--root", str(checkout),
                        "--parts", "4",
                        "--html", str(out),
                        "--title", "test page",
                    ]
                )
            self.assertEqual(rc, 0)
            page = out.read_text(encoding="utf-8")

        self.assertIn("<title>test page</title>", page)

        # Summary strip: the same counts as docs/SEAM-TEST.md at 4 balanced parts.
        metrics = dict(re.findall(r'data-metric="([a-z]+)" data-count="(\d+)"', page))
        self.assertEqual(
            metrics,
            {
                "claims": "28",
                "single": "12",
                "cross": "10",
                "exhaustive": "6",
                "straddled": "10",
                "unprovable": "6",
            },
        )

        # One row per claim, and a known claim's text is present.
        self.assertEqual(page.count('<tr class="claim'), 28)
        self.assertIn("Source generator for the FHE Solidity", page)
        self.assertIn("codegen/templates.ts", page)

        # Self-contained: no external assets.
        self.assertNotIn("<link", page)
        self.assertNotIn("<script", page)
        self.assertNotIn("url(", page)


if __name__ == "__main__":
    unittest.main()
