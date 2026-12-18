#!/usr/bin/env python3
"""Run a scenario matrix through OpenCode session control and record every receipt.

Each scenario is a repository, a task and a sealed answer key. Each arm is a
context budget (`whole` or a token cap). A run packs the repository once with
`resident.py pack`, sends the packed request to SubQ Savant in a fresh OpenCode
session, scores the answer against the key (lexical and strict quote-grounded),
checks every citation, and writes one JSON record with the provider's own token
counts and the OpenCode session id.

Usage:
  python3 scripts/bench.py list
  python3 scripts/bench.py seal
  python3 scripts/bench.py run --scenario aiohttp-pool --arm whole
  python3 scripts/bench.py matrix --arms whole,200k --jobs 2
  python3 scripts/bench.py import-recorded
  python3 scripts/bench_charts.py
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BENCH = ROOT / "bench"
RUNS = BENCH / "runs"
WORK = BENCH / "work"
SCENARIOS = BENCH / "scenarios.json"
SEAL = BENCH / "SEAL.json"
DEFAULT_MODEL = "opencode-go/subq-savant-1.4-free"
PROMPT_MESSAGE = (
    "Read the attached request and follow it exactly. Answer from the attached "
    "repository content only; do not use tools, do not read other files, and do "
    "not modify anything. Return the answer in the requested format."
)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def load_scenarios() -> dict:
    if not SCENARIOS.exists():
        sys.exit(f"missing {SCENARIOS.relative_to(ROOT)}")
    return json.loads(SCENARIOS.read_text())


def scenario_by_id(sid: str) -> dict:
    for s in load_scenarios()["scenarios"]:
        if s["id"] == sid:
            return s
    sys.exit(f"unknown scenario: {sid} (see `bench.py list`)")


def repo_path(scenario: dict) -> Path:
    p = Path(scenario["repo"])
    return p if p.is_absolute() else (ROOT / p)


def arm_budget(arm: str) -> int:
    if arm == "whole":
        return 0
    m = re.fullmatch(r"(\d+)(k|m)", arm)
    if not m:
        sys.exit(f"bad arm: {arm} (use whole, 200k, 1m, ...)")
    n = int(m.group(1))
    return n * (1000 if m.group(2) == "k" else 1_000_000)


def sealed(scenario: dict) -> bool:
    if not SEAL.exists():
        return False
    key = ROOT / scenario["key"]
    if not key.exists():
        return False
    data = json.loads(SEAL.read_text())
    return data.get("keys", {}).get(scenario["id"], {}).get("sha256") == sha256_file(key)


def cmd_list(_: argparse.Namespace) -> int:
    for s in load_scenarios()["scenarios"]:
        state = "sealed" if sealed(s) else "unsealed"
        print(f"{s['id']:<22} {state:<9} arms={','.join(s.get('arms', ['whole'])):<18} {s['family']}")
    return 0


def cmd_seal(_: argparse.Namespace) -> int:
    data = json.loads(SEAL.read_text()) if SEAL.exists() else {"version": 1, "keys": {}}
    for s in load_scenarios()["scenarios"]:
        key = ROOT / s["key"]
        if key.exists():
            digest = sha256_file(key)
            prev = data["keys"].get(s["id"], {})
            if prev.get("sha256") == digest:
                continue
            data["keys"][s["id"]] = {
                "path": s["key"],
                "sha256": digest,
                "sealed_utc": utc_now(),
            }
    SEAL.write_text(json.dumps(data, indent=2) + "\n")
    print(f"sealed {len(data['keys'])} key(s) -> {SEAL.relative_to(ROOT)}")
    return 0


def pack(scenario: dict, arm: str) -> dict:
    WORK.mkdir(parents=True, exist_ok=True)
    task = (ROOT / scenario["task"]).read_text()
    budget = arm_budget(arm)
    out = WORK / f"{scenario['id']}.{arm}.pack.md"
    cmd = [
        sys.executable,
        str(HERE / "resident.py"),
        "pack",
        str(repo_path(scenario)),
        "--task",
        task,
        "--window",
        "4000000",
        "--out",
        str(out),
    ]
    if budget:
        cmd += ["--max-total-tokens", str(budget)]
    cmd += scenario.get("pack_args", [])
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"pack failed: {proc.stderr[-2000:]}")
    log = proc.stderr.strip().splitlines()
    summary = next((ln for ln in log if ln.startswith("packed ")), log[-1] if log else "")
    m = re.search(r"packed (\d+) files, ~([\d.]+)([km]?) tokens", summary, re.I)
    files = int(m.group(1)) if m else len(re.findall(r"^### ", out.read_text(), re.M))
    tokens = 0.0
    if m:
        unit = (m.group(3) or "").lower()
        tokens = float(m.group(2)) * (1000 if unit == "k" else 1_000_000 if unit == "m" else 1)
    return {
        "path": out,
        "files": files,
        "tokens_estimate": int(tokens),
        "prompt_sha256": sha256_file(out),
        "bytes": out.stat().st_size,
        "budget": budget,
        "pack_log": log[-1] if log else "",
    }


def run_opencode(pack_path: Path, model: str, timeout: int) -> dict:
    cmd = [
        "opencode", "run",
        "-m", model,
        "--format", "json",
        "--archived",
    ]
    stdin_text = None
    if pack_path.stat().st_size > 9_500_000:
        # `--file` refuses attachments over 10 MiB; the message itself has no such cap.
        stdin_text = pack_path.read_text() + "\n\n" + PROMPT_MESSAGE
    else:
        cmd += ["--file", str(pack_path), PROMPT_MESSAGE]
    started = time.time()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=stdin_text)
    except subprocess.TimeoutExpired as exc:
        return {
            "outcome": "timeout",
            "duration_s": round(time.time() - started, 1),
            "answer": (exc.stdout or "")[-20000:] if isinstance(exc.stdout, str) else "",
            "events": [],
        }
    duration = round(time.time() - started, 1)
    events = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    session_id = next((e.get("sessionID") for e in events if e.get("sessionID")), "")
    usage = {"input": 0, "output": 0, "reasoning": 0, "cache": {"read": 0, "write": 0}}
    steps = []
    texts = []
    for e in events:
        part = e.get("part", {})
        if e.get("type") == "step_finish":
            tok = part.get("tokens", {})
            cache = tok.get("cache", {})
            steps.append({
                "input": int(tok.get("input", 0)),
                "output": int(tok.get("output", 0)),
                "reasoning": int(tok.get("reasoning", 0)),
                "cache": {"read": int(cache.get("read", 0)), "write": int(cache.get("write", 0))},
            })
            usage["input"] += int(tok.get("input", 0))
            usage["output"] += int(tok.get("output", 0))
            usage["reasoning"] += int(tok.get("reasoning", 0))
            usage["cache"]["read"] += int(cache.get("read", 0))
            usage["cache"]["write"] += int(cache.get("write", 0))
        if e.get("type") == "text" and part.get("text"):
            texts.append(part["text"])
    outcome = "succeeded" if proc.returncode == 0 and texts else "failed"
    return {
        "outcome": outcome,
        "duration_s": duration,
        "session_id": session_id,
        "usage": usage,
        "steps": steps,
        "answer": "\n".join(texts),
        "events": events,
        "returncode": proc.returncode,
        "stderr_tail": proc.stderr[-1500:],
    }


def export_session(session_id: str) -> dict:
    if not session_id:
        return {}
    proc = subprocess.run(
        ["opencode", "session", "export", "--sanitize", session_id],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        return {"error": proc.stderr[-500:]}
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"error": "unparseable session export"}
    info = data.get("info", {})
    return {
        "id": info.get("id"),
        "title": info.get("title"),
        "tokens": info.get("tokens"),
        "cost": info.get("cost"),
        "time": info.get("time"),
    }


FILE_HEADER = re.compile(r"^### `([^`]+)`$")


def pack_paths(pack_path: Path) -> list[str]:
    """Paths of the files actually included in a packed request.

    A file block is `### `path`` followed by a fenced code block; an in-file Markdown
    heading can look the same, so the fence is required.
    """
    lines = pack_path.read_text(errors="replace").splitlines()
    paths = []
    for i, line in enumerate(lines):
        m = FILE_HEADER.match(line.strip())
        if not m:
            continue
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j < len(lines) and re.match(r"^`{3,}", lines[j].strip()):
            paths.append(m.group(1))
    return paths


def ceiling(pack_path: Path, key_path: Path) -> dict:
    """How many sealed facts a budget could possibly recover: is the fact's file in the pack?"""
    included = set(pack_paths(pack_path))
    facts = []
    for line in key_path.read_text().splitlines():
        m = re.match(r"\s*(?:[-*]\s*)?FACT:\s*(.+)\s*\|\s*(.+?)\s*$", line, re.I)
        if m:
            facts.append(m.group(2).strip())
    visible = [p for p in facts if p in included]
    return {
        "visible": len(visible),
        "total": len(facts),
        "ratio": round(len(visible) / max(1, len(facts)), 4),
        "per_fact": facts,
    }


def score(scenario: dict, answer: str) -> dict:
    import resident
    import score_run

    facts = score_run.parse_key((ROOT / scenario["key"]).read_text())
    lex = score_run.score(facts, answer)
    strict = score_run.score_strict(facts, answer, repo_path(scenario))
    cites = resident.check_citations(repo_path(scenario), answer)
    quotes = resident.check_quotes(repo_path(scenario), answer)
    return {
        "facts": len(facts),
        "lexical": f"{sum(r['status'] == 'COVERED' for r in lex)}/{len(facts)}",
        "strict": f"{sum(r['status'] == 'COVERED' for r in strict)}/{len(facts)}",
        "lexical_recall": round(sum(r["status"] == "COVERED" for r in lex) / max(1, len(facts)), 4),
        "strict_recall": round(sum(r["status"] == "COVERED" for r in strict) / max(1, len(facts)), 4),
        "lexical_rows": lex,
        "strict_rows": strict,
        "citations": {
            "checked": len(cites),
            "ok": sum(r["status"] == "ok" for r in cites),
            "bad": sum(r["status"] != "ok" for r in cites),
        },
        "quotes": {
            "checked": len(quotes),
            "ok": sum(r["status"] == "ok" for r in quotes),
            "bad": sum(r["status"] != "ok" for r in quotes),
        },
    }


def run_one(sid: str, arm: str, model: str, timeout: int, force: bool) -> dict:
    scenario = scenario_by_id(sid)
    started = utc_now()
    RUNS.mkdir(parents=True, exist_ok=True)
    record_path = RUNS / f"{sid}.{arm}.json"
    if record_path.exists() and not force:
        print(f"skip {sid}/{arm}: {record_path.name} exists (use --force)")
        return json.loads(record_path.read_text())
    if not sealed(scenario):
        raise RuntimeError(f"{sid}: key is not sealed; run `bench.py seal` first")
    print(f"[{sid}/{arm}] packing {scenario['repo']} ...", flush=True)
    pk = pack(scenario, arm)
    print(f"[{sid}/{arm}] packed {pk['files']} files ~{pk['tokens_estimate']} tokens; calling Savant ...", flush=True)
    res = run_opencode(pk["path"], model, timeout)
    answer_path = RUNS / f"{sid}.{arm}.answer.md"
    answer_path.write_text(res.get("answer", ""))
    sc = score(scenario, res.get("answer", ""))
    session = export_session(res.get("session_id", ""))
    usage = res.get("usage", {})
    usage_note = None
    if (usage.get("cache") or {}).get("read", 0) > usage.get("input", 0):
        usage["prompt_tokens"] = usage.get("input", 0) + usage["cache"]["read"]
        usage_note = ("The provider reported the prompt mostly as cache.read; prompt_tokens is "
                      "input + cache.read. The raw fields are unchanged.")
    record = {
        "version": 1,
        "source": "live",
        "scenario": sid,
        "family": scenario["family"],
        "arm": arm,
        "model": model,
        "repo": scenario["repo"],
        "task": scenario["task"],
        "key": scenario["key"],
        "key_sha256": sha256_file(ROOT / scenario["key"]),
        "start_utc": started,
        "duration_s": res.get("duration_s"),
        "outcome": res.get("outcome"),
        "error": (res.get("stderr_tail") or "")[-800:],
        "pack": {k: pk[k] for k in ("files", "tokens_estimate", "prompt_sha256", "bytes", "budget", "pack_log")},
        "ceiling": ceiling(pk["path"], ROOT / scenario["key"]),
        "session": session,
        "usage": res.get("usage", {}),
        "steps": res.get("steps", []),
        "usage_note": usage_note,
        "answer": str(answer_path.relative_to(ROOT)),
        "score": sc,
    }
    record_path.write_text(json.dumps(record, indent=2) + "\n")
    print(
        f"[{sid}/{arm}] {record['outcome']} in {record['duration_s']}s; "
        f"input={record['usage'].get('input', 0)} strict={sc['strict']} lexical={sc['lexical']} "
        f"citations={sc['citations']['ok']}/{sc['citations']['checked']}",
        flush=True,
    )
    return record


def cmd_run(args: argparse.Namespace) -> int:
    run_one(args.scenario, args.arm, args.model, args.timeout, args.force)
    return 0


def cmd_matrix(args: argparse.Namespace) -> int:
    arms = [a for a in args.arms.split(",") if a]
    jobs = []
    for s in load_scenarios()["scenarios"]:
        if args.scenarios and s["id"] not in args.scenarios.split(","):
            continue
        for arm in arms:
            if arm not in s.get("arms", ["whole"]) and not args.all_arms:
                continue
            jobs.append((s["id"], arm))
    print(f"{len(jobs)} run(s), jobs={args.jobs}")
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = {
            pool.submit(run_one, sid, arm, args.model, args.timeout, args.force): (sid, arm)
            for sid, arm in jobs
        }
        for fut in concurrent.futures.as_completed(futures):
            sid, arm = futures[fut]
            try:
                fut.result()
            except Exception as exc:  # noqa: BLE001 - report and continue the matrix
                failures.append(f"{sid}/{arm}: {exc}")
                print(f"[{sid}/{arm}] FAILED: {exc}", file=sys.stderr, flush=True)
    if failures:
        print("\nfailures:\n  " + "\n  ".join(failures), file=sys.stderr)
        return 1
    return 0


RECORDED = [
    # scenario, arm, answer, usage json, repo checkout
    ("aiohttp-timeout", "whole", "examples/run-aiohttp-1m/answer.md", "examples/run-aiohttp-1m/meta.json", ".checkouts/aiohttp"),
    ("aiohttp-timeout", "100k", "examples/run-aiohttp-1m/dose/100k.answer.md", "examples/run-aiohttp-1m/dose/100k.usage.json", ".checkouts/aiohttp"),
    ("aiohttp-timeout", "400k", "examples/run-aiohttp-1m/dose/400k.answer.md", "examples/run-aiohttp-1m/dose/400k.usage.json", ".checkouts/aiohttp"),
    ("aiohttp-timeout", "700k", "examples/run-aiohttp-1m/dose/700k.answer.md", "examples/run-aiohttp-1m/dose/700k.usage.json", ".checkouts/aiohttp"),
    ("aiohttp-timeout", "200k", "examples/run-aiohttp-1m/split/200k-truncation.answer.md", "examples/run-aiohttp-1m/split/200k-truncation.usage.json", ".checkouts/aiohttp"),
    ("aiohttp-timeout", "rag-iter-200k", "examples/run-aiohttp-1m/split/rag-iter-200k.answer.md", "examples/run-aiohttp-1m/split/rag-iter-200k.usage.json", ".checkouts/aiohttp"),
    ("aiohttp-timeout", "top-k", "examples/run-aiohttp-1m/split/rag-topk.answer.md", "examples/run-aiohttp-1m/split/rag-topk.usage.json", ".checkouts/aiohttp"),
    ("aiohttp-timeout", "1m", "examples/run-aiohttp-1m/split/1m-context.answer.md", "examples/run-aiohttp-1m/split/1m-context.usage.json", ".checkouts/aiohttp"),
    ("prometheus-scrape", "whole", "examples/run-prometheus-3m/answer.md", "examples/run-prometheus-3m/meta.json", ".checkouts/prometheus"),
    ("prometheus-scrape", "200k", "examples/run-prometheus-3m/split/200k.answer.md", "examples/run-prometheus-3m/split/200k.usage.json", ".checkouts/prometheus"),
    ("prometheus-scrape", "1m", "examples/run-prometheus-3m/split/1m.answer.md", "examples/run-prometheus-3m/split/1m.usage.json", ".checkouts/prometheus"),
]


def cmd_import_recorded(_: argparse.Namespace) -> int:
    RUNS.mkdir(parents=True, exist_ok=True)
    keys = {
        "aiohttp-timeout": "examples/run-aiohttp-1m/key.md",
        "prometheus-scrape": "examples/run-prometheus-3m/key.md",
    }
    tasks = {
        "aiohttp-timeout": "examples/run-aiohttp-1m/task.md",
        "prometheus-scrape": "examples/run-prometheus-3m/task.md",
    }
    families = {
        "aiohttp-timeout": "client timeout lifecycle",
        "prometheus-scrape": "scrape -> storage",
    }
    n = 0
    for sid, arm, answer, usage, checkout in RECORDED:
        answer_p = ROOT / answer
        usage_p = ROOT / usage
        if not answer_p.exists() or not usage_p.exists():
            print(f"skip {sid}/{arm}: missing {answer if not answer_p.exists() else usage}")
            continue
        target = RUNS / f"{sid}.{arm}.json"
        if target.exists() and json.loads(target.read_text()).get("source") == "live":
            print(f"skip {sid}/{arm}: a live record already exists")
            continue
        data = json.loads(usage_p.read_text())
        if "usage" in data:
            usage_obj = data["usage"]
            session = {"id": data.get("session_id"), "tokens": usage_obj}
            prompt = data.get("request", {})
        else:
            usage_obj = data
            session = {"id": None, "tokens": usage_obj}
            prompt = {}
        scenario = {"id": sid, "repo": checkout, "key": keys[sid], "task": tasks[sid]}
        sc = score(scenario, answer_p.read_text())
        record = {
            "version": 1,
            "source": "recorded",
            "scenario": sid,
            "family": families.get(sid, "recorded"),
            "arm": arm,
            "model": DEFAULT_MODEL,
            "repo": checkout,
            "task": tasks[sid],
            "key": keys[sid],
            "key_sha256": sha256_file(ROOT / keys[sid]),
            "outcome": "succeeded",
            "pack": prompt,
            "session": session,
            "usage": usage_obj,
            "answer": answer,
            "score": sc,
        }
        (RUNS / f"{sid}.{arm}.json").write_text(json.dumps(record, indent=2) + "\n")
        n += 1
    print(f"imported {n} recorded run(s) -> {RUNS.relative_to(ROOT)}")
    return 0


def cmd_ceilings(_: argparse.Namespace) -> int:
    """Backfill the structural ceiling on records whose packed request is still on disk."""
    n = 0
    for p in sorted(RUNS.glob("*.json")):
        d = json.loads(p.read_text())
        pack_path = WORK / f"{d['scenario']}.{d['arm']}.pack.md"
        key_path = ROOT / (d.get("key") or "")
        if not pack_path.exists() or not key_path.exists():
            continue
        d["ceiling"] = ceiling(pack_path, key_path)
        p.write_text(json.dumps(d, indent=2) + "\n")
        n += 1
        print(f"{d['scenario']:<20} {d['arm']:<14} ceiling {d['ceiling']['visible']}/{d['ceiling']['total']}")
    print(f"backfilled {n} record(s)")
    return 0


def cmd_ledger(_: argparse.Namespace) -> int:
    """A hash-chained ledger over every bench record, so a later edit breaks the chain."""
    entries = []
    prev = "0" * 64
    for p in sorted(RUNS.glob("*.json")):
        digest = sha256_file(p)
        body = {"file": p.name, "sha256": digest, "prev": prev}
        entry = dict(body)
        entry["hash"] = sha256_bytes(json.dumps(body, sort_keys=True).encode())
        entries.append(entry)
        prev = entry["hash"]
    (BENCH / "LEDGER.jsonl").write_text("\n".join(json.dumps(e) for e in entries) + "\n")
    print(f"ledger: {len(entries)} record(s), head {prev[:16]}")
    return 0


def cmd_usage(_: argparse.Namespace) -> int:
    records = sorted(RUNS.glob("*.json")) if RUNS.exists() else []
    total = 0
    for p in records:
        d = json.loads(p.read_text())
        total += int(d.get("usage", {}).get("input", 0) or d.get("session", {}).get("tokens", {}).get("input", 0) or 0)
    print(f"{len(records)} run(s), {total:,} provider input tokens recorded")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list", help="list scenarios and whether their key is sealed")
    p.set_defaults(func=cmd_list)
    p = sub.add_parser("seal", help="record the sha256 of every key before any run")
    p.set_defaults(func=cmd_seal)
    p = sub.add_parser("run", help="run one scenario/arm")
    p.add_argument("--scenario", required=True)
    p.add_argument("--arm", default="whole")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("matrix", help="run several scenarios/arms")
    p.add_argument("--scenarios", help="comma-separated ids (default: all)")
    p.add_argument("--arms", default="whole")
    p.add_argument("--all-arms", action="store_true", help="run an arm even if the scenario does not list it")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_matrix)
    p = sub.add_parser("import-recorded", help="turn shipped example runs into bench records")
    p.set_defaults(func=cmd_import_recorded)
    p = sub.add_parser("ceilings", help="backfill the structural ceiling from packed requests on disk")
    p.set_defaults(func=cmd_ceilings)
    p = sub.add_parser("usage", help="sum the provider input tokens in bench/runs")
    p.set_defaults(func=cmd_usage)
    p = sub.add_parser("ledger", help="hash-chain every bench record into bench/LEDGER.jsonl")
    p.set_defaults(func=cmd_ledger)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
