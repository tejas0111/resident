#!/usr/bin/env python3
"""Write the three verifier verdicts for examples/forks.

This is an authored example of the fork-merge protocol, not model output: the
script plays three verifiers with deterministic checks over
calibration/fixture-02 and writes VERDICT-01.md .. VERDICT-03.md.

Every line is computed from the repository:

- VERDICT-01 checks that the citations used as evidence resolve.
- VERDICT-02 executes the discount invariant.
- VERDICT-03 runs the test that is supposed to catch its violation.

Run from anywhere; paths are resolved from this file.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FIXTURE = ROOT / "calibration" / "fixture-02"

# The citations the example relies on, as file:line in the fixture.
EVIDENCE = (
    "billing/config.py:4",
    "billing/pricing.py:9",
    "billing/pricing.py:11",
    "tests/test_pricing.py:6",
)


def resolve(citation: str) -> tuple[bool, str]:
    """A path:line citation resolves when the file exists and the line is in range."""
    path, _, line = citation.rpartition(":")
    target = FIXTURE / path
    if not target.is_file():
        return False, f"{citation}: file missing"
    lines = len(target.read_text(encoding="utf-8").splitlines())
    if not line.isdigit() or not 1 <= int(line) <= lines:
        return False, f"{citation}: line out of range 1..{lines}"
    return True, citation


def run(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code], cwd=FIXTURE, text=True, capture_output=True
    )


def main() -> int:
    resolved = [resolve(c) for c in EVIDENCE]
    if all(ok for ok, _ in resolved):
        inv1 = f"INV-1: PASS -- {len(resolved)}/{len(resolved)} citations resolve: {', '.join(EVIDENCE)}"
    else:
        bad = "; ".join(msg for ok, msg in resolved if not ok)
        inv1 = f"INV-1: FAIL -- {bad}"

    price = run("from billing import pricing; print(pricing.apply_discount(1000, 10))")
    got = price.stdout.strip()
    if price.returncode == 0 and got == "900":
        inv2_exec = "INV-2: PASS -- billing/pricing.py:9-11: apply_discount(1000, 10) returned 900"
    else:
        inv2_exec = (
            "INV-2: FAIL -- billing/pricing.py:9-11: apply_discount(1000, 10) returned "
            f"{got or price.stderr.strip()}, expected 900; the discount is multiplied in twice"
        )

    test = run(
        "from tests.test_pricing import test_discount_ten_percent; "
        "test_discount_ten_percent(); print('test passed')"
    )
    if test.returncode == 0:
        inv2_test = (
            "INV-2: PASS -- tests/test_pricing.py:4-6: test_discount_ten_percent passes; "
            "it asserts 810, so it witnesses the current output, not the intended 900"
        )
    else:
        tail = (test.stderr.strip().splitlines() or ["no output"])[-1]
        inv2_test = f"INV-2: FAIL -- tests/test_pricing.py:4-6: the test fails: {tail}"

    verdicts = {
        "VERDICT-01.md": f"""# VERDICT-01 -- falsify

Fork brief: `fork-01-falsify.md`
Check: refute the claims; first make sure every citation used as evidence resolves.

{inv1}
""",
        "VERDICT-02.md": f"""# VERDICT-02 -- exhaustive

Fork brief: `fork-02-exhaustive.md`
Check: execute the discount invariant instead of trusting the test.

{inv1}
{inv2_exec}
""",
        "VERDICT-03.md": f"""# VERDICT-03 -- test-gap

Fork brief: `fork-03-test-gap.md`
Check: run the test that is supposed to catch a pricing violation.

{inv1}
{inv2_test}
""",
    }
    for name, body in verdicts.items():
        (HERE / name).write_text(body, encoding="utf-8")
        print(f"wrote {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
