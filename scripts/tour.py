#!/usr/bin/env python3
"""Tour: run the real Resident workflow end to end on the bundled fixture.

Every stage shells out to scripts/resident.py -- the tour reimplements nothing.
It reads calibration/fixture-02 and writes every artifact under --out
(default /data/tmp/resident-tour, created fresh), never inside the repository.

    python3 scripts/tour.py
    python3 scripts/tour.py --out /data/tmp/my-tour

Offline and deterministic. Exits non-zero if any stage fails; the last line is
`13/13 stages passed in Ns`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RESIDENT = HERE / "resident.py"
FIXTURE = REPO / "calibration" / "fixture-02"
ANSWER = REPO / "calibration" / "runs" / "fixture-02-resident" / "answer.md"
DEFAULT_OUT = Path("/data/tmp/resident-tour")
WINDOW = 4_000_000
TASK = "Explore the billing service and report what matters."
MARKER = ".resident-tour"


class StageError(RuntimeError):
    """A stage did not prove what it set out to prove."""


def rel(path: Path) -> str:
    return str(path.relative_to(REPO))


def run_cli(
    args: list[str],
    log: Path | None = None,
    expect: tuple[int, ...] = (0,),
) -> subprocess.CompletedProcess:
    """Run the real CLI from the repo root and keep its full output on disk."""
    env = dict(os.environ)
    # Keep the repository byte-identical: no __pycache__ writes from imports.
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, str(RESIDENT), *args],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        env=env,
    )
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        body = proc.stdout
        if proc.stderr:
            body += ("\n" if body and not body.endswith("\n") else "") + "[stderr]\n" + proc.stderr
        log.write_text(body, encoding="utf-8")
    if proc.returncode not in expect:
        tail = (proc.stderr or proc.stdout).strip().splitlines()[-4:]
        raise StageError(
            f"`resident {args[0]}` exited {proc.returncode}, expected {expect}: " + " | ".join(tail)
        )
    return proc


class Tour:
    def __init__(self, out: Path):
        self.out = out
        self.state: dict[str, object] = {}
        self.passed = 0
        self.failed = 0

    def dir(self, name: str) -> Path:
        d = self.out / name
        d.mkdir(parents=True, exist_ok=True)
        return d


# --------------------------------------------------------------------------- stages


def stage_manifest(t: Tour) -> tuple[str, Path]:
    d = t.dir("manifest")
    proc = run_cli(["manifest", rel(FIXTURE), "--window", str(WINDOW), "--json"], log=d / "manifest.log")
    (d / "manifest.json").write_text(proc.stdout, encoding="utf-8")
    data = json.loads(proc.stdout)
    files = data["totals"]["files"]
    tokens = data["totals"]["tokens"]
    zone = data["zone"]["name"]
    if files <= 0 or tokens <= 0:
        raise StageError("manifest is empty")
    if zone not in {"Green", "Amber", "Red", "Black"}:
        raise StageError(f"unknown zone {zone!r}")
    t.state["manifest"] = data
    return f"manifest: {files} files, {tokens:,} tokens, {zone} at window {WINDOW:,}", d / "manifest.json"


def stage_pack(t: Tour) -> tuple[str, Path]:
    d = t.dir("pack")
    pack = d / "pack.md"
    receipt = d / "receipt.json"
    run_cli(
        [
            "pack", rel(FIXTURE), "--task", TASK, "--line-numbers",
            "--out", str(pack), "--receipt", str(receipt),
        ],
        log=d / "pack.log",
    )
    if not pack.is_file() or not receipt.is_file():
        raise StageError("pack did not write pack.md and receipt.json")
    if not re.search(r"(?m)^\d+\|", pack.read_text(encoding="utf-8")):
        raise StageError("--line-numbers produced no NNNN| prefixes")
    data = json.loads(receipt.read_text(encoding="utf-8"))
    if data.get("schema") != "resident-prefix-v1":
        raise StageError(f"unexpected receipt schema {data.get('schema')!r}")
    packed = int(data["prompt_tokens"])
    if packed <= 0 or not data["files"]:
        raise StageError("receipt has no files or no tokens")
    t.state["receipt"] = data
    t.state["packed_tokens"] = packed
    return f"pack: {len(data['files'])} files as one request, every source line numbered ({packed:,} tokens)", pack


def stage_map(t: Tour) -> tuple[str, Path]:
    d = t.dir("map")
    out = d / "REPO_MAP.md"
    run_cli(["map", rel(FIXTURE), "--window", str(WINDOW), "--out", str(out)], log=d / "map.log")
    text = out.read_text(encoding="utf-8")
    for section in ("## Modules", "## Entry points", "## Invariants", "## Risk hotspots"):
        if section not in text:
            raise StageError(f"REPO_MAP.md is missing {section!r}")
    return "map: REPO_MAP skeleton with modules, entry points, invariants and hotspots", out


def stage_zone(t: Tour) -> tuple[str, Path]:
    packed = t.state.get("packed_tokens")
    if not isinstance(packed, int):
        raise StageError("requires the pack stage's token count")
    d = t.dir("zone")
    proc = run_cli(["zone", "--tokens", str(packed), "--window", str(WINDOW)], log=d / "zone.txt")
    m = re.search(r"^Zone:\s+(\w+)", proc.stdout, re.MULTILINE)
    if not m:
        raise StageError("zone printed no Zone line")
    if "Headroom:" not in proc.stdout:
        raise StageError("zone printed no Headroom line")
    return f"zone: {packed:,} packed tokens -> {m.group(1)} zone with headroom at the {WINDOW:,} window", d / "zone.txt"


def stage_check(t: Tour) -> tuple[str, Path]:
    manifest = t.state.get("manifest")
    receipt = t.state.get("receipt")
    if not isinstance(manifest, dict) or not isinstance(receipt, dict):
        raise StageError("requires the manifest and pack stages")
    d = t.dir("check")
    ckpt = d / "checkpoint.md"
    files = manifest["files"]
    paths = [f["path"] for f in files]
    anchor = max(files, key=lambda f: f["tokens"])["path"]
    invariants = [
        "INV-1: every resident file appears in exactly one split part",
        "INV-2: the pack receipt matches the tree immediately after packing",
        "INV-3: a checkpoint with every resume field parses its occupancy",
    ]
    ckpt.write_text(
        "\n".join(
            [
                "# Checkpoint: fixture-02 tour",
                "",
                f"MISSION: {TASK}",
                f"OCCUPANCY: {receipt['prompt_tokens']:,} / {WINDOW:,}",
                f"RESIDENT SET: {len(paths)} files -- {', '.join(paths[:3])}, ...",
                "DECISIONS:",
                "- Pack the whole fixture; it is far inside the window.",
                "INVARIANTS:",
                *[f"- {row}" for row in invariants],
                "EVIDENCE:",
                f"- {anchor}:1 -- packed in full with line numbers",
                "OPEN:",
                "- None; the fixture is small enough to hold whole.",
                "NEXT:",
                "- Run the verifier forks on the split parts.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    proc = run_cli(["check", str(ckpt)], log=d / "check.txt")
    if "PASS: checkpoint has every resume field." not in proc.stdout:
        raise StageError("check did not pass the generated checkpoint")
    t.state["checkpoint"] = ckpt
    t.state["invariants"] = [row.split(":", 1)[0] for row in invariants]
    return f"check: generated checkpoint validates ({len(invariants)} invariants, occupancy parses)", ckpt


def stage_split(t: Tour) -> tuple[str, Path]:
    manifest = t.state.get("manifest")
    d = t.dir("split")
    run_cli(["split", rel(FIXTURE), "--parts", "2", "--out-dir", str(d)], log=d / "split.log")
    parts = sorted(d.glob("part-*.txt"))
    if len(parts) != 2:
        raise StageError(f"expected 2 part lists, found {len(parts)}")
    union = [p for part in parts for p in part.read_text(encoding="utf-8").split()]
    if len(union) != len(set(union)):
        raise StageError("a file appears in more than one part")
    if isinstance(manifest, dict) and set(union) != {f["path"] for f in manifest["files"]}:
        raise StageError("the parts do not cover the manifest's file set")
    return f"split: 2 balanced parts partitioning all {len(union)} files", parts[0]


def stage_fork(t: Tour) -> tuple[str, Path]:
    pack = t.out / "pack" / "pack.md"
    if not pack.is_file():
        raise StageError("requires the pack stage")
    d = t.dir("fork")
    run_cli(["fork", str(pack), "--roles", "2", "--out", str(d)], log=d / "fork.log")
    meta_path = d / "FORK.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("schema") != "resident-fork-v1":
        raise StageError(f"unexpected FORK.json schema {meta.get('schema')!r}")
    if len(meta["roles"]) != 2 or len(meta["forks"]) != 2:
        raise StageError("fork did not produce 2 roles")
    for name in meta["forks"]:
        if not (d / name).is_file():
            raise StageError(f"missing fork prompt {name}")
    return f"fork: {len(meta['roles'])} verifier prompts sharing one {meta['prefix_tokens']:,}-token prefix", meta_path


def stage_fork_plan(t: Tour) -> tuple[str, Path]:
    ckpt = t.state.get("checkpoint")
    invariants = t.state.get("invariants")
    if not isinstance(ckpt, Path) or not isinstance(invariants, list):
        raise StageError("requires the check stage")
    d = t.dir("fork-plan")
    run_cli(["fork-plan", "--checkpoint", str(ckpt), "--forks", "2", "--out", str(d)], log=d / "fork-plan.log")
    briefs = sorted(d.glob("verifier-*.md"))
    if len(briefs) != 2:
        raise StageError(f"expected 2 verifier briefs, found {len(briefs)}")
    bodies = [b.read_text(encoding="utf-8") for b in briefs]
    for inv in invariants:
        seen = sum(1 for body in bodies if f"- {inv}:" in body)
        if seen != 1:
            raise StageError(f"{inv} appears in {seen} briefs, expected exactly 1")
    return f"fork-plan: {len(invariants)} invariants partitioned into {len(briefs)} independent verifier briefs", briefs[0]


def stage_drift(t: Tour) -> tuple[str, Path]:
    receipt = t.out / "pack" / "receipt.json"
    if not receipt.is_file():
        raise StageError("requires the pack stage")
    d = t.dir("drift")
    proc = run_cli(["drift", "--receipt", str(receipt), "--root", rel(FIXTURE)], log=d / "drift.txt")
    if "none -- the tree matches the receipt" not in proc.stdout:
        raise StageError("drift reported changes immediately after packing")
    m = re.search(r"^drift: (\d+) modified, (\d+) removed, (\d+) added$", proc.stdout, re.MULTILINE)
    if not m or any(int(x) for x in m.groups()):
        raise StageError("drift counts are not all zero")
    return "drift: 0 modified, 0 removed, 0 added -- the receipt matches the live tree", d / "drift.txt"


def stage_seam(t: Tour) -> tuple[str, Path]:
    if not ANSWER.is_file():
        raise StageError(f"missing stored answer: {rel(ANSWER)}")
    d = t.dir("seam")
    proc = run_cli(["seam", "--answer", rel(ANSWER), "--root", rel(FIXTURE)], log=d / "seam.txt")
    m = re.search(
        r"^seam test: (\d+) claims .*\(single (\d+), cross (\d+), exhaustive (\d+)\)",
        proc.stdout,
        re.MULTILINE,
    )
    if not m:
        raise StageError("seam printed no summary")
    claims = int(m.group(1))
    if claims == 0:
        raise StageError("seam classified no claims")
    return (
        f"seam: {claims} claims classified (single {m.group(2)}, cross {m.group(3)}, "
        f"exhaustive {m.group(4)}); proper splits cannot see all of them",
        d / "seam.txt",
    )


def stage_verify(t: Tour) -> tuple[str, Path]:
    if not ANSWER.is_file():
        raise StageError(f"missing stored answer: {rel(ANSWER)}")
    d = t.dir("verify")
    # Exit 1 is a citation verdict about the answer, not a tool error: the stored
    # answer has some unresolvable citations. Exit 2 or no summary is a failure.
    proc = run_cli(["verify", rel(ANSWER), "--root", rel(FIXTURE)], log=d / "verify.txt", expect=(0, 1))
    m = re.search(r"^checked (\d+) citations: (\d+) ok, (\d+) bad$", proc.stdout, re.MULTILINE)
    if not m:
        raise StageError("verify printed no citation summary")
    total, ok, bad = (int(x) for x in m.groups())
    if total == 0:
        raise StageError("verify checked no citations")
    return f"verify: {total} citations checked, {ok} ok, {bad} bad (the answer's own paths; exit {proc.returncode})", d / "verify.txt"


def stage_report(t: Tour) -> tuple[str, Path]:
    d = t.dir("report")
    proc = run_cli(["report", rel(FIXTURE), "--window", str(WINDOW)], log=d / "report.md")
    if "# Resident report:" not in proc.stdout or "## What fits" not in proc.stdout:
        raise StageError("report is missing its sections")
    return "report: the judge-facing report card for the fixture (an inventory, not a score)", d / "report.md"


def stage_dose(t: Tour) -> tuple[str, Path]:
    d = t.dir("dose")
    run_cli(["dose", rel(FIXTURE), "--task", TASK, "--dry-run", "--out", str(d)], log=d / "dose.log")
    payload = json.loads((d / "dose.json").read_text(encoding="utf-8"))
    rows = payload.get("rows") or []
    if not rows:
        raise StageError("dose planned no budgets")
    if any(r["coverage"] <= 0 for r in rows):
        raise StageError("a dose budget sees nothing")
    return f"dose: {len(rows)} context budgets planned for one task, no model call", d / "dose.json"


STAGES = [
    ("manifest", stage_manifest),
    ("pack", stage_pack),
    ("map", stage_map),
    ("zone", stage_zone),
    ("check", stage_check),
    ("split", stage_split),
    ("fork", stage_fork),
    ("fork-plan", stage_fork_plan),
    ("drift", stage_drift),
    ("seam", stage_seam),
    ("verify", stage_verify),
    ("report", stage_report),
    ("dose", stage_dose),
]


# --------------------------------------------------------------------------- runner


def run_tour(out: Path) -> int:
    out = Path(out).resolve()
    repo = REPO.resolve()
    if out == repo or repo in out.parents:
        print(f"error: refusing to write artifacts inside the repository: {out}", file=sys.stderr)
        return 2
    if out.exists():
        if not out.is_dir():
            print(f"error: --out is not a directory: {out}", file=sys.stderr)
            return 2
        if any(out.iterdir()) and not (out / MARKER).exists():
            print(
                f"error: {out} exists and is not a previous tour output; remove it or pick another --out",
                file=sys.stderr,
            )
            return 2
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / MARKER).write_text("resident tour artifacts; safe to delete\n", encoding="utf-8")

    tour = Tour(out)
    started = time.monotonic()
    print(f"resident tour -- {REPO}")
    print(f"fixture: {rel(FIXTURE)}   artifacts: {out}")
    print()
    for name, stage in STAGES:
        try:
            proof, artifact = stage(tour)
        except StageError as exc:
            tour.failed += 1
            print(f"[FAIL] {name} -- {exc}")
        except Exception as exc:  # a crashed stage still must not stop the report
            tour.failed += 1
            print(f"[FAIL] {name} -- {type(exc).__name__}: {exc}")
        else:
            tour.passed += 1
            print(f"[PASS] {name} -- {proof} -- {artifact}")
    elapsed = time.monotonic() - started
    total = len(STAGES)
    print()
    print(f"{tour.passed}/{total} stages passed in {elapsed:.1f}s")
    return 0 if tour.passed == total else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="tour", description="Run the Resident workflow end to end on the bundled fixture."
    )
    p.add_argument(
        "--out",
        default=str(DEFAULT_OUT),
        help=f"artifact directory, created fresh (default: {DEFAULT_OUT})",
    )
    args = p.parse_args(argv)
    return run_tour(Path(args.out))


if __name__ == "__main__":
    raise SystemExit(main())
