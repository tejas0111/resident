#!/usr/bin/env python3
"""MCP server for Resident: the CLI and the benchmark as ten tools an agent can call.

    python3 scripts/resident_mcp.py

Speaks the Model Context Protocol over stdio (newline-delimited JSON-RPC 2.0). Tools:
`manifest`, `pack`, `verify`, `check`, `bench_list`, `bench_receipt`, `report`, `dose`,
`seam`, `key_verify`. Stdlib only, no network.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import resident  # noqa: E402

VERSION = resident.VERSION
PROTOCOL = "2024-11-05"

TOOLS = [
    {
        "name": "manifest",
        "description": "Inventory a repository: file and token totals, load order, zone at a window size.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "repository path"},
                "window": {"type": "integer", "description": "context window in tokens (default 4000000)"},
            },
            "required": ["root"],
        },
    },
    {
        "name": "pack",
        "description": "Build one request containing the whole working set: mission, map, every text file, output contract.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
                "task": {"type": "string", "description": "the mission for this request"},
                "window": {"type": "integer"},
                "cache_order": {"type": "boolean", "description": "stable set first, mission last, for prefix reuse"},
            },
            "required": ["root", "task"],
        },
    },
    {
        "name": "verify",
        "description": "Check every path:line citation in an answer against a repository.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "answer": {"type": "string", "description": "answer file path"},
                "root": {"type": "string", "description": "repository the citations are relative to"},
                "quotes": {"type": "boolean", "description": "also check backticked quotes near their citation"},
            },
            "required": ["answer", "root"],
        },
    },
    {
        "name": "check",
        "description": "Validate a checkpoint: required resume fields and the occupancy line.",
        "inputSchema": {
            "type": "object",
            "properties": {"checkpoint": {"type": "string", "description": "checkpoint file path"}},
            "required": ["checkpoint"],
        },
    },
    {
        "name": "bench_list",
        "description": "List the sealed-key benchmark scenarios, their arms, seal state and recorded runs.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "bench_receipt",
        "description": "One benchmark receipt: provider usage, OpenCode session id, structural ceiling and sealed-key score for a scenario/arm.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scenario": {"type": "string", "description": "scenario id, e.g. aiohttp-pool"},
                "arm": {"type": "string", "description": "arm, e.g. whole or 200k"},
            },
            "required": ["scenario", "arm"],
        },
    },
    {
        "name": "report",
        "description": "A report card for any repository: what fits at 1M/2M/4M, what a budget can see, citation validity, and what it did not check.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string"},
                "task": {"type": "string"},
                "answer": {"type": "string"},
            },
            "required": ["root"],
        },
    },
    {
        "name": "dose",
        "description": "How much context one task needs at several budgets: files, tokens, coverage, estimated input and cost per budget. Plans only: no key, no model call.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "repository path"},
                "task": {"type": "string", "description": "task file path (or task text)"},
                "budgets": {"type": "string", "description": "comma-separated budgets, e.g. 100k,200k,whole (default 100k,200k,whole)"},
                "window": {"type": "integer", "description": "context window in tokens (default 4000000)"},
            },
            "required": ["root"],
        },
    },
    {
        "name": "seam",
        "description": "Per-claim seam analysis of an answer against a repository: claims by kind, and how many a split cannot see.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "answer": {"type": "string", "description": "answer file path"},
                "root": {"type": "string", "description": "repository the answer cites"},
                "parts": {"type": "integer", "description": "how many parts to split into (default 4)"},
            },
            "required": ["answer", "root"],
        },
    },
    {
        "name": "key_verify",
        "description": "Check an answer key against a seal: compare the key's sha256 with the hash recorded in the seal file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "key file path"},
                "seal": {"type": "string", "description": "seal file (bench/SEAL.json, key.seal.json, ...)"},
            },
            "required": ["key", "seal"],
        },
    },
]


def _text(s: str, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": s}], "isError": is_error}


BENCH = HERE.parent / "bench"


def _bench_list() -> list[dict]:
    scenarios = json.loads((BENCH / "scenarios.json").read_text(encoding="utf-8")).get("scenarios", [])
    seal = {}
    if (BENCH / "SEAL.json").is_file():
        seal = json.loads((BENCH / "SEAL.json").read_text(encoding="utf-8")).get("keys", {})
    runs: dict[str, list[str]] = {}
    for p in sorted((BENCH / "runs").glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        runs.setdefault(d.get("scenario", ""), []).append(d.get("arm", ""))
    return [
        {
            "id": s["id"],
            "family": s.get("family", ""),
            "arms_planned": s.get("arms", ["whole"]),
            "sealed": bool(seal.get(s["id"])),
            "runs": runs.get(s["id"], []),
        }
        for s in scenarios
    ]


def _bench_receipt(scenario: str, arm: str) -> dict:
    safe = re.compile(r"[A-Za-z0-9._-]+")
    if not safe.fullmatch(scenario) or not safe.fullmatch(arm):
        return _text("invalid scenario or arm", is_error=True)
    path = BENCH / "runs" / f"{scenario}.{arm}.json"
    if not path.is_file():
        return _text(f"no receipt for {scenario}/{arm}", is_error=True)
    d = json.loads(path.read_text(encoding="utf-8"))
    keep = {k: d.get(k) for k in ("scenario", "arm", "source", "model", "outcome", "duration_s", "usage", "ceiling", "session", "key_sha256")}
    keep["pack"] = {k: (d.get("pack") or {}).get(k) for k in ("files", "tokens_estimate", "prompt_sha256", "budget")}
    keep["score"] = {k: (d.get("score") or {}).get(k) for k in ("facts", "strict", "lexical", "strict_recall", "lexical_recall", "citations", "quotes")}
    return _text(json.dumps(keep, indent=2))


def _seal_hash(seal: dict, key: Path, seal_path: Path) -> str | None:
    """The hash a seal records for a key: a top-level field, or the matching `keys` entry.

    Accepts `key_sha256`/`sha256` at the top level (a key.seal.json) and the
    `{"keys": {name: {"path", "sha256"}}}` shape of bench/SEAL.json. Entries are
    matched by resolved path first, then by the key's file name.
    """
    for field in ("key_sha256", "sha256"):
        if isinstance(seal.get(field), str):
            return seal[field]
    entries = seal.get("keys")
    if not isinstance(entries, dict):
        return None
    key_res = key.resolve()
    by_path: set[str] = set()
    by_name: set[str] = set()
    every: set[str] = set()
    for entry in entries.values():
        if isinstance(entry, str):
            digest, rel = entry, ""
        elif isinstance(entry, dict):
            digest = entry.get("sha256") or entry.get("key_sha256")
            rel = entry.get("path") or ""
        else:
            continue
        if not isinstance(digest, str):
            continue
        every.add(digest)
        if not rel:
            continue
        if Path(rel).name == key.name:
            by_name.add(digest)
        for base in (Path.cwd(), seal_path.parent, seal_path.parent.parent, key_res.parent):
            if (base / rel).resolve() == key_res:
                by_path.add(digest)
    for group in (by_path, by_name, every if len(every) == 1 else set()):
        if len(group) == 1:
            return next(iter(group))
        if group:
            return None  # ambiguous: never guess between different sealed hashes
    return None


def call_tool(name: str, a: dict) -> dict:
    root = Path(a.get("root", "."))
    window = int(a.get("window") or resident.WINDOW_DEFAULT)
    try:
        if name == "manifest":
            files, skipped = resident.collect_files(root)
            return _text(resident.render_manifest(root, files, skipped, window))
        if name == "pack":
            files, _ = resident.collect_files(root)
            prompt, included, _ = resident.build_pack(
                root, files, a.get("task", ""), window, cache_order=bool(a.get("cache_order"))
            )
            return _text(prompt)
        if name == "verify":
            answer = Path(a["answer"])
            rows = resident.check_citations(root, answer.read_text(encoding="utf-8", errors="replace"))
            bad = [r for r in rows if r["status"] != "ok"]
            quotes = resident.check_quotes(root, answer.read_text(encoding="utf-8", errors="replace")) if a.get("quotes") else []
            qbad = [q for q in quotes if q["status"] != "ok"]
            summary = {"total": len(rows), "ok": len(rows) - len(bad), "bad": len(bad),
                       "rows": rows, "quotes_bad": len(qbad)}
            return _text(json.dumps(summary, indent=2), is_error=bool(bad or qbad))
        if name == "check":
            text = Path(a["checkpoint"]).read_text(encoding="utf-8", errors="replace")
            missing, present, occupancy = resident.check_checkpoint(text)
            ok = not missing and occupancy is not None
            return _text(json.dumps({"missing": missing, "present": present,
                                     "occupancy": occupancy, "pass": ok}, indent=2), is_error=not ok)
        if name == "bench_list":
            return _text(json.dumps(_bench_list(), indent=2))
        if name == "bench_receipt":
            return _bench_receipt(str(a.get("scenario", "")), str(a.get("arm", "")))
        if name == "report":
            task = a.get("task", "")
            if task and Path(task).is_file():
                task = Path(task).read_text(encoding="utf-8")
            return _text(resident.render_report(resident.build_report(root, task, a.get("answer", ""), window)))
        if name == "dose":
            import dose

            if not root.is_dir():
                return _text(f"not a directory: {root}", is_error=True)
            task = str(a.get("task") or "")
            if task:
                tp = Path(task)
                task = tp.read_text(encoding="utf-8") if tp.is_file() else task
            files, _ = resident.collect_files(root)
            total = sum(f.tokens for f in files)
            budgets = sorted({dose.parse_budget(x, total)
                              for x in str(a.get("budgets") or "100k,200k,whole").split(",") if x.strip()})
            rows = dose.plan(root, task, budgets, window)
            for r in rows:
                r.pop("prompt", None)
            summary = {"root": str(root.resolve()), "files": len(files), "tokens": total,
                       "knee": None, "rows": rows}
            return _text(json.dumps(summary, indent=2))
        if name == "seam":
            import seam_test

            answer = Path(a["answer"])
            if not root.is_dir() or not answer.is_file():
                return _text("missing answer file or repo root", is_error=True)
            text = answer.read_text(encoding="utf-8", errors="replace")
            claims = [c for c in (seam_test.classify(u, root.resolve())
                                  for u in seam_test.units(text)) if c]
            classes = {k: sum(1 for c in claims if c["kind"] == k)
                       for k in ("single", "cross", "exhaustive")}
            part_counts = [int(x) for x in str(a.get("parts") or 4).split(",") if x.strip()]
            results = []
            for n in part_counts:
                for strategy, builder in seam_test.STRATEGIES.items():
                    if n > len({f for c in claims for f in c["files"]}):
                        continue
                    row = seam_test.evaluate(claims, builder(root, n))
                    row["strategy"] = strategy
                    results.append(row)
            payload = {"answer": str(answer), "root": str(root.resolve()), "unit": "paragraph",
                       "claims": len(claims), "classes": classes, "results": results}
            return _text(json.dumps(payload, indent=2))
        if name == "key_verify":
            key, seal_path = Path(a["key"]), Path(a["seal"])
            if not key.is_file():
                return _text(f"no such key file: {key}", is_error=True)
            if not seal_path.is_file():
                return _text(f"no such seal file: {seal_path}", is_error=True)
            digest = hashlib.sha256(key.read_bytes()).hexdigest()
            seal = json.loads(seal_path.read_text(encoding="utf-8"))
            sealed = _seal_hash(seal, key, seal_path) if isinstance(seal, dict) else None
            if not sealed:
                return _text(f"no recorded key hash in {seal_path}", is_error=True)
            ok = digest == sealed
            out = {"ok": ok, "key_sha256": digest[:12], "sealed_sha256": sealed[:12]}
            return _text(json.dumps(out), is_error=not ok)
        return _text(f"unknown tool: {name}", is_error=True)
    except (OSError, ValueError, KeyError) as exc:
        return _text(f"{type(exc).__name__}: {exc}", is_error=True)


def handle(req: dict) -> dict | None:
    method = req.get("method", "")
    rid = req.get("id")
    if method.startswith("notifications/"):
        return None
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": PROTOCOL,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "resident", "version": VERSION},
        }}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = req.get("params", {})
        return {"jsonrpc": "2.0", "id": rid, "result": call_tool(params.get("name", ""), params.get("arguments", {}))}
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"method not found: {method}"}}


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}), flush=True)
            continue
        resp = handle(req)
        if resp is not None:
            print(json.dumps(resp), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
