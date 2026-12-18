#!/usr/bin/env python3
"""MCP server for Resident: the CLI as five tools an agent can call.

    python3 scripts/resident_mcp.py

Speaks the Model Context Protocol over stdio (newline-delimited JSON-RPC 2.0). Tools:
`manifest`, `pack`, `verify`, `check`, `report`. Stdlib only, no network.
"""

from __future__ import annotations

import json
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
]


def _text(s: str, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": s}], "isError": is_error}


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
        if name == "report":
            task = a.get("task", "")
            if task and Path(task).is_file():
                task = Path(task).read_text(encoding="utf-8")
            return _text(resident.render_report(resident.build_report(root, task, a.get("answer", ""), window)))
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
