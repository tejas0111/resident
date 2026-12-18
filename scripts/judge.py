#!/usr/bin/env python3
"""One command a judge can run: every check that must agree, and a non-zero exit if any does not.

    make judge          # offline: tests, calibration cells, paired test, count lint, manifest
    FHEVM_ROOT=... make judge   # also verifies the recorded answer's citations

No network, no model, no key. Each row prints PASS/FAIL with the measured value.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
ROWS: list[tuple[str, str, str]] = []  # PASS / FAIL / SKIP

# Every calibration cell, with the value the README reports. A drift here is a FAIL.
CELLS = [
    ("fixture-01 resident", "calibration/keys/fixture-01.md", "calibration/runs/fixture-01/answer.md", [], "6/6"),
    ("fixture-01 rag-iter", "calibration/keys/fixture-01.md", "calibration/runs/fixture-01-rag-iter/answer.md", [], "4/6"),
    ("fixture-01 resident strict", "calibration/keys/fixture-01.md", "calibration/runs/fixture-01/answer.md", ["--strict-quotes", "--root", "calibration/fixture-01"], "5/6"),
    ("fixture-01 rag-iter strict", "calibration/keys/fixture-01.md", "calibration/runs/fixture-01-rag-iter/answer.md", ["--strict-quotes", "--root", "calibration/fixture-01"], "4/6"),
    ("fixture-02 resident", "calibration/keys/fixture-02.md", "calibration/runs/fixture-02-resident/answer.md", [], "9/9"),
    ("fixture-02 rag-iter", "calibration/keys/fixture-02.md", "calibration/runs/fixture-02-rag-iter/answer.md", [], "7/9"),
    ("fixture-02 resident strict", "calibration/keys/fixture-02.md", "calibration/runs/fixture-02-resident/answer.md", ["--strict-quotes", "--root", "calibration/fixture-02"], "6/9"),
    ("fixture-02 rag-iter strict", "calibration/keys/fixture-02.md", "calibration/runs/fixture-02-rag-iter/answer.md", ["--strict-quotes", "--root", "calibration/fixture-02"], "4/9"),
]

# Counted prose is a credibility surface: every mention must equal the real number.
COUNTED = re.compile(r"(\d+)\s+(?:stdlib unittest cases|passing tests|tests)|\((\d+) cases\)")
COUNTED_FILES = ("README.md", "CHANGELOG.md", "SKILL.md", "docs", "demo", "scripts", "integrations", "references", "assets")


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)


def add(ok: bool, name: str, detail: str) -> None:
    ROWS.append(("PASS" if ok else "FAIL", name, detail))


def skip(name: str, detail: str) -> None:
    ROWS.append(("SKIP", name, detail))


def check_tests() -> int:
    r = run([PY, "scripts/test_resident.py"])
    m = re.search(r"Ran (\d+) tests", r.stderr + r.stdout)
    n = int(m.group(1)) if m else 0
    add(r.returncode == 0 and n > 0, "test suite", f"{n} tests, exit {r.returncode}")
    return n


def check_cells() -> None:
    for name, key, answer, extra, want in CELLS:
        r = run([PY, "scripts/score_run.py", "--key", key, "--answer", answer, *extra])
        m = re.search(r"recall: (\d+/\d+)", r.stdout)
        got = m.group(1) if m else "none"
        add(got == want, f"calibration: {name}", f"{got} (expected {want})")


def check_paired() -> None:
    r = run([PY, "scripts/score_run.py", "--key", "calibration/keys/fixture-02.md",
             "--compare", "calibration/runs/fixture-02-resident/answer.md",
             "calibration/runs/fixture-02-rag-iter/answer.md"])
    m = re.search(r"exact McNemar p = ([0-9.]+)", r.stdout)
    got = m.group(1) if m else "none"
    add(got == "0.5", "paired test (fixture-02)", f"p = {got} (expected 0.5, descriptive only)")


def check_counts(n: int) -> None:
    bad = []
    for entry in COUNTED_FILES:
        base = ROOT / entry
        paths = [base] if base.is_file() else (base.rglob("*") if base.is_dir() else [])
        for p in paths:
            if not p.is_file() or p.suffix not in {".md", ".py"} or ".git" in p.parts:
                continue
            for m in COUNTED.finditer(p.read_text(encoding="utf-8", errors="replace")):
                num = int(m.group(1) or m.group(2))
                if num != n:
                    bad.append(f"{p.relative_to(ROOT)} says {num}")
    add(not bad, "counted prose", "every test count matches" if not bad else f"{n} actual: " + ", ".join(bad[:6]))


def check_manifest() -> None:
    r = run([PY, "scripts/resident.py", "manifest", ".", "--window", "4000000"])
    m = re.search(r"Files: (\d+) text files", r.stdout)
    add(r.returncode == 0 and bool(m), "manifest", f"{m.group(1) if m else '?'} text files")


def check_aiohttp() -> None:
    """The >1M receipt must agree with itself, and its citations must resolve on a checkout."""
    meta = json.loads((ROOT / "examples/run-aiohttp-1m/meta.json").read_text(encoding="utf-8"))
    used = meta["usage"]["input"]
    sha = meta["request"]["prompt_sha256"]
    committed = (ROOT / "examples/run-aiohttp-1m/prompt.sha256").read_text(encoding="utf-8").split()[0]
    add(used >= 1_000_000 and sha == committed, "aiohttp receipt",
        f"{used:,} input tokens, prompt {sha[:12]}")
    facts = sum(1 for ln in (ROOT / "examples/run-aiohttp-1m/key.md").read_text(encoding="utf-8").splitlines()
                if ln.strip().startswith("- FACT:"))
    for mode, field in (("lexical", "lexical"), ("strict", "strict_quote_grounded")):
        recall = json.loads((ROOT / f"examples/run-aiohttp-1m/score.{mode}.json").read_text(encoding="utf-8"))["recall"]
        got = round(recall * facts)
        claimed = int(meta["score"][field].split("/")[0])
        add(got == claimed, f"aiohttp score ({mode})", f"score file {got}/{facts}, meta {claimed}/{facts}")
    r = run([PY, "scripts/score_run.py", "--key", "examples/run-aiohttp-1m/key-b.md",
             "--answer", "examples/run-aiohttp-1m/answer.md"])
    m = re.search(r"recall: (\d+/\d+)", r.stdout)
    got = m.group(1) if m else "none"
    add(got == "15/16", "aiohttp key B", f"{got} (expected 15/16)")
    root = os.environ.get("AIOHTTP_ROOT")
    if not root and (ROOT / ".checkouts/aiohttp").is_dir():
        root = str(ROOT / ".checkouts/aiohttp")
    if not root:
        skip("aiohttp citations", "set AIOHTTP_ROOT to an aiohttp checkout")
        return
    r = run([PY, "scripts/resident.py", "verify", "examples/run-aiohttp-1m/answer.md", "--root", root])
    m = re.search(r"checked (\d+) citations: (\d+) ok, (\d+) bad", r.stdout)
    add(r.returncode == 0 and bool(m), "aiohttp citations",
        f"{m.group(1)} checked, {m.group(3)} bad" if m else f"exit {r.returncode}")


def check_prometheus() -> None:
    meta = json.loads((ROOT / "examples/run-prometheus-3m/meta.json").read_text(encoding="utf-8"))
    used = meta["usage"]["input"]
    sha = meta["request"]["prompt_sha256"]
    committed = (ROOT / "examples/run-prometheus-3m/prompt.sha256").read_text(encoding="utf-8").split()[0]
    add(used >= 3_000_000 and sha == committed, "prometheus receipt", f"{used:,} input tokens, prompt {sha[:12]}")
    facts = sum(1 for ln in (ROOT / "examples/run-prometheus-3m/key.md").read_text(encoding="utf-8").splitlines()
                if re.match(r"\s*(?:[-*]\s*)?FACT:", ln, re.IGNORECASE))
    for mode, field in (("lexical", "lexical"), ("strict", "strict_quote_grounded")):
        recall = json.loads((ROOT / f"examples/run-prometheus-3m/score.{mode}.json").read_text(encoding="utf-8"))["recall"]
        got = round(recall * facts)
        claimed = int(meta["score"][field].split("/")[0])
        add(got == claimed, f"prometheus score ({mode})", f"score file {got}/{facts}, meta {claimed}/{facts}")


def check_split() -> None:
    """Re-score every arm of the split comparison from the published key."""
    key = "examples/run-aiohttp-1m/key.md"
    arms = [
        ("whole", "examples/run-aiohttp-1m/answer.md", "15/16", "15/16"),
        ("200k", "examples/run-aiohttp-1m/split/200k-truncation.answer.md", "9/16", "3/16"),
        ("rag-iter", "examples/run-aiohttp-1m/split/rag-iter-200k.answer.md", "10/16", "0/16"),
        ("rag-topk", "examples/run-aiohttp-1m/split/rag-topk.answer.md", "3/16", "0/16"),
        ("1M", "examples/run-aiohttp-1m/split/1m-context.answer.md", "15/16", "15/16"),
        ("100k", "examples/run-aiohttp-1m/dose/100k.answer.md", "8/16", "0/16"),
        ("400k", "examples/run-aiohttp-1m/dose/400k.answer.md", "13/16", "13/16"),
        ("700k", "examples/run-aiohttp-1m/dose/700k.answer.md", "15/16", "15/16"),
    ]
    root = os.environ.get("AIOHTTP_ROOT")
    if not root and (ROOT / ".checkouts/aiohttp").is_dir():
        root = str(ROOT / ".checkouts/aiohttp")
    for name, answer, want_lex, want_strict in arms:
        r = run([PY, "scripts/score_run.py", "--key", key, "--answer", answer])
        m = re.search(r"recall: (\d+/\d+)", r.stdout)
        got = m.group(1) if m else "none"
        add(got == want_lex, f"split lexical ({name})", f"{got} (expected {want_lex})")
        if not root:
            continue
        r = run([PY, "scripts/score_run.py", "--key", key, "--answer", answer, "--strict-quotes", "--root", root])
        m = re.search(r"recall: (\d+/\d+)", r.stdout)
        got = m.group(1) if m else "none"
        add(got == want_strict, f"split strict ({name})", f"{got} (expected {want_strict})")
    if not root:
        skip("split strict", "set AIOHTTP_ROOT to an aiohttp checkout")


def check_verify() -> None:
    root = os.environ.get("FHEVM_ROOT")
    if not root and (ROOT / ".checkouts/fhevm").is_dir():
        root = str(ROOT / ".checkouts/fhevm")
    if not root:
        skip("citation verify", "set FHEVM_ROOT to a fhevm-solidity checkout")
        return
    r = run([PY, "scripts/resident.py", "verify", "examples/run-T1-fhevm/answer.md", "--root", root])
    m = re.search(r"checked (\d+) citations: (\d+) ok, (\d+) bad", r.stdout)
    add(r.returncode == 0 and bool(m), "citation verify",
        f"{m.group(1)} checked, {m.group(3)} bad" if m else f"exit {r.returncode}")


def check_bench() -> None:
    """Every bench record must point at a key whose hash was sealed before the run."""
    import hashlib

    seal_path = ROOT / "bench" / "SEAL.json"
    runs = sorted((ROOT / "bench" / "runs").glob("*.json"))
    if not seal_path.exists() or not runs:
        skip("bench receipts", "no sealed benchmark records yet")
        return
    seal = json.loads(seal_path.read_text(encoding="utf-8")).get("keys", {})
    bad = []
    live = 0
    for p in runs:
        d = json.loads(p.read_text(encoding="utf-8"))
        sid = d.get("scenario")
        if d.get("source") != "live":
            continue
        live += 1
        key = ROOT / (d.get("key") or "")
        want = seal.get(sid, {}).get("sha256")
        got = hashlib.sha256(key.read_bytes()).hexdigest() if key.is_file() else None
        if not want or got != want or d.get("key_sha256") != want:
            bad.append(f"{p.name}: key hash not sealed")
        if d.get("outcome") == "succeeded" and not (d.get("usage") or {}).get("input"):
            bad.append(f"{p.name}: no provider usage")
        ceil = d.get("ceiling") or {}
        if str(sid).endswith("-oracle") and ceil.get("total") and ceil.get("visible") != ceil["total"]:
            bad.append(f"{p.name}: oracle ceiling {ceil['visible']}/{ceil['total']}")
    add(not bad, "bench receipts", f"{live} live run(s), every key hash sealed" if not bad else ", ".join(bad[:4]))


def check_bench_prompts() -> None:
    """A committed packed prompt must decompress to the hash its run record quotes."""
    import gzip
    import hashlib

    proofs = sorted((ROOT / "bench" / "proofs").glob("*.pack.md.gz"))
    if not proofs:
        skip("bench prompts", "no packed prompt proofs committed")
        return
    bad = []
    for p in proofs:
        rec = ROOT / "bench" / "runs" / (p.name.replace(".pack.md.gz", ".json"))
        if not rec.exists():
            bad.append(f"{p.name}: no run record")
            continue
        want = json.loads(rec.read_text(encoding="utf-8")).get("pack", {}).get("prompt_sha256")
        got = hashlib.sha256(gzip.decompress(p.read_bytes())).hexdigest()
        if not want or got != want:
            bad.append(f"{p.name}: hash mismatch")
    add(not bad, "bench prompts", f"{len(proofs)} packed prompt(s) match their recorded sha256" if not bad else ", ".join(bad))


def check_bench_ledger() -> None:
    """The bench ledger must cover every record, and its hash chain must verify."""
    import hashlib

    ledger = ROOT / "bench" / "LEDGER.jsonl"
    runs = sorted((ROOT / "bench" / "runs").glob("*.json"))
    if not ledger.exists() or not runs:
        skip("bench ledger", "no ledger yet")
        return
    entries = [json.loads(ln) for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
    by_file = {e["file"]: e for e in entries}
    bad = []
    prev = "0" * 64
    for e in entries:
        body = {"file": e["file"], "sha256": e["sha256"], "prev": e["prev"]}
        want = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        if e["prev"] != prev or e["hash"] != want:
            bad.append(f"{e['file']}: chain broken")
        prev = e["hash"]
    for p in runs:
        if p.name not in by_file:
            bad.append(f"{p.name}: not in ledger")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != by_file[p.name]["sha256"]:
            bad.append(f"{p.name}: changed since the ledger")
    add(not bad, "bench ledger", f"{len(entries)} record(s), chain head {prev[:12]}" if not bad else ", ".join(bad[:4]))


def main() -> int:
    n = check_tests()
    check_cells()
    check_paired()
    check_counts(n)
    check_manifest()
    check_aiohttp()
    check_prometheus()
    check_split()
    check_verify()
    check_bench()
    check_bench_prompts()
    check_bench_ledger()

    width = max(len(name) for _, name, _ in ROWS)
    for status, name, detail in ROWS:
        print(f"[{status}] {name.ljust(width)}  {detail}")
    failed = [r for r in ROWS if r[0] == "FAIL"]
    skipped = [r for r in ROWS if r[0] == "SKIP"]
    print(f"\n{len(ROWS) - len(failed) - len(skipped)}/{len(ROWS) - len(skipped)} checks passed"
          + (f", {len(skipped)} skipped" if skipped else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
