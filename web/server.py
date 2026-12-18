#!/usr/bin/env python3
"""Resident Console -- stdlib-only web server.

Serves the JSON API from the design contract
(docs/superpowers/specs/2026-12-18-web-console-design.md) plus the static frontend.
Read-only over the repository: no shell, no outbound network, no writes.

    python3 web/server.py --port 8080
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

# Never drop __pycache__ into the repository when importing the CLI modules.
sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import resident  # noqa: E402
import score_run  # noqa: E402

MAX_BODY_BYTES = 1024 * 1024
ANSWER_CAP = 200_000
# How much of an oversized body we are willing to drain before closing, so the
# client can still read the 413 instead of seeing a connection reset.
DRAIN_CAP = 2 * 1024 * 1024
MAX_BUDGETS = 8
MAX_BUDGET_TOKENS = 100_000_000

RUNS_DIR = REPO_ROOT / "bench" / "runs"
CHARTS_DIR = REPO_ROOT / "bench" / "charts"
STATIC_DIR = REPO_ROOT / "web" / "static"
CLAIMS_FILE = REPO_ROOT / "docs" / "CLAIMS.md"
HERO_FILE = REPO_ROOT / "assets" / "hero.svg"
PLANTED_REPO = "calibration/fixture-01"
PLANTED_ANSWER_FILE = REPO_ROOT / "examples" / "planted-defect" / "answer.md"
# What examples/planted-defect/answer.md is built to trigger. The endpoint
# refuses to serve a stale example rather than show a demo that catches nothing.
PLANTED_EXPECT = {"citations_bad": 2, "quotes_bad": 1}

# The only repositories the demo endpoints will touch. Callers send an id,
# never a path.
DEMO_REPOS = {
    "calibration/fixture-01": "calibration fixture: a small task-queue service (API, auth, store, worker)",
    "calibration/fixture-02": "calibration fixture: a small billing service (pricing, invoices, refunds, API)",
}

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


class ApiError(Exception):
    """A caller-visible error: status code plus a short message."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --------------------------------------------------------------------------- data


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def load_run_records() -> list[dict]:
    """Every parseable bench run record, sorted by scenario then arm."""
    records: list[dict] = []
    if not RUNS_DIR.is_dir():
        return records
    for path in sorted(RUNS_DIR.glob("*.json")):
        record = _read_json(path)
        if isinstance(record, dict) and record.get("scenario") and record.get("arm"):
            records.append(record)
    records.sort(key=lambda r: (str(r.get("scenario")), str(r.get("arm"))))
    return records


def run_entry(record: dict) -> dict:
    score = record.get("score") or {}
    ceiling = record.get("ceiling") or {}
    session = record.get("session") or {}
    session_tokens = session.get("tokens") or {}
    usage = record.get("usage") or {}
    citations = score.get("citations") or {}

    input_tokens = usage.get("input")
    if input_tokens is None:
        input_tokens = session_tokens.get("input")

    visible, total = ceiling.get("visible"), ceiling.get("total")
    ceiling_label = f"{visible}/{total}" if total is not None else None

    return {
        "scenario": record.get("scenario"),
        "arm": record.get("arm"),
        "source": record.get("source"),
        "outcome": record.get("outcome"),
        "input_tokens": input_tokens,
        "strict": score.get("strict"),
        "strict_recall": score.get("strict_recall"),
        "lexical": score.get("lexical"),
        "ceiling": ceiling_label,
        "session_id": session.get("id"),
        "citations_ok": citations.get("ok"),
        "citations_checked": citations.get("checked"),
    }


def summary_payload() -> dict:
    records = load_run_records()
    runs = [run_entry(r) for r in records]

    by_scenario: dict[str, int] = {}
    by_arm: dict[str, int] = {}
    by_source: dict[str, int] = {}
    by_outcome: dict[str, int] = {}
    for run in runs:
        for key, bucket in (
            ("scenario", by_scenario),
            ("arm", by_arm),
            ("source", by_source),
            ("outcome", by_outcome),
        ):
            value = run.get(key)
            if value is None:
                continue
            bucket[str(value)] = bucket.get(str(value), 0) + 1

    recalls = [r["strict_recall"] for r in runs if isinstance(r.get("strict_recall"), (int, float))]
    counts = {
        "runs": len(runs),
        "scenarios": len(by_scenario),
        "arms": len(by_arm),
        "by_scenario": by_scenario,
        "by_arm": by_arm,
        "by_source": by_source,
        "by_outcome": by_outcome,
        "strict_recall_mean": round(sum(recalls) / len(recalls), 4) if recalls else None,
    }
    return {"counts": counts, "runs": runs}


def _run_path(scenario: str, arm: str) -> Path | None:
    """Resolve /api/run/<scenario>/<arm> to a record inside bench/runs, or None."""
    for part in (scenario, arm):
        if not part or part in (".", "..") or "/" in part or "\\" in part or "\0" in part:
            return None
    runs = RUNS_DIR.resolve()
    target = (runs / f"{scenario}.{arm}.json").resolve()
    try:
        target.relative_to(runs)
    except ValueError:
        return None
    return target if target.is_file() else None


def _answer_text(record: dict, scenario: str, arm: str) -> str:
    candidates: list[Path] = []
    answer = record.get("answer")
    if isinstance(answer, str) and answer:
        candidates.append(REPO_ROOT / answer)
    candidates.append(RUNS_DIR / f"{scenario}.{arm}.answer.md")

    root = REPO_ROOT.resolve()
    for candidate in candidates:
        try:
            target = candidate.resolve()
            target.relative_to(root)
        except (OSError, ValueError):
            continue
        if target.is_file():
            try:
                return target.read_text(encoding="utf-8", errors="replace")[:ANSWER_CAP]
            except OSError:
                return ""
    return ""


def _split_table_row(line: str) -> list[str]:
    """Split a markdown table row on pipes that are outside code spans."""
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    cells: list[str] = []
    buf: list[str] = []
    in_code = False
    escaped = False
    for ch in line:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "`":
            in_code = not in_code
            buf.append(ch)
        elif ch == "|" and not in_code:
            cells.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    cells.append("".join(buf))
    return [c.strip() for c in cells]


def load_claims() -> list[dict]:
    if not CLAIMS_FILE.is_file():
        return []
    rows: list[dict] = []
    for line in CLAIMS_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = _split_table_row(line)
        if len(cells) < 4:
            continue
        if cells[0].lower() == "claim":
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append({"claim": cells[0], "artifact": cells[2], "status": cells[3]})
    return rows


# --------------------------------------------------------------------------- demo


def resolve_demo_repo(repo) -> Path:
    """Map an allowlist id to its directory; reject everything else."""
    if not isinstance(repo, str) or repo not in DEMO_REPOS:
        raise ApiError(400, "repo must be one of: " + ", ".join(sorted(DEMO_REPOS)))
    root = REPO_ROOT.resolve()
    entry = (root / repo).resolve()
    try:
        entry.relative_to(root)
    except ValueError:
        raise ApiError(400, f"repo path escapes the repository: {repo}") from None
    if not entry.is_dir():
        raise ApiError(400, f"repo is not available: {repo}")
    return entry


def parse_budget(value, total: int, name: str = "budget") -> int:
    if isinstance(value, bool) or value is None:
        raise ApiError(400, f"{name} must be a token count")
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
    elif isinstance(value, str):
        text = value.strip().lower().replace(",", "")
        if text in ("whole", "all", "full"):
            return max(total, 1)
        multiplier = {"k": 1_000, "m": 1_000_000}.get(text[-1:], 1)
        digits = text[:-1] if text[-1:] in ("k", "m") else text
        try:
            number = int(float(digits) * multiplier)
        except (ValueError, OverflowError):
            raise ApiError(400, f"{name} must be a token count like 200000, 200k or whole") from None
    else:
        raise ApiError(400, f"{name} must be a token count")
    if number <= 0:
        raise ApiError(400, f"{name} must be positive")
    if number > MAX_BUDGET_TOKENS:
        raise ApiError(400, f"{name} is too large (max {MAX_BUDGET_TOKENS})")
    return number


def demo_repos() -> list[dict]:
    out = []
    for repo_id, why in DEMO_REPOS.items():
        try:
            root = resolve_demo_repo(repo_id)
            files, _ = resident.collect_files(root)
        except (ApiError, OSError):
            continue
        out.append(
            {
                "id": repo_id,
                "files": len(files),
                "tokens": sum(f.tokens for f in files),
                "why": why,
            }
        )
    return out


def demo_manifest(payload: dict) -> dict:
    root = resolve_demo_repo(payload.get("repo"))
    files, skipped = resident.collect_files(root)
    total = sum(f.tokens for f in files)
    budget = parse_budget(payload.get("budget", resident.WINDOW_DEFAULT), total)
    return {"text": resident.render_manifest(root, files, skipped, budget)}


def demo_dose(payload: dict) -> dict:
    root = resolve_demo_repo(payload.get("repo"))
    task = payload.get("task", "")
    if not isinstance(task, str):
        raise ApiError(400, "task must be a string")

    raw = payload.get("budgets")
    if isinstance(raw, str):
        parts = [p for p in raw.split(",") if p.strip()]
    elif isinstance(raw, list):
        parts = raw
    else:
        raise ApiError(400, "budgets must be a list of token counts or a comma-separated string")
    if not parts:
        raise ApiError(400, "budgets must not be empty")
    if len(parts) > MAX_BUDGETS:
        raise ApiError(400, f"at most {MAX_BUDGETS} budgets per call")

    files, _ = resident.collect_files(root)
    total = sum(f.tokens for f in files)
    budgets = sorted({parse_budget(part, total, "budget") for part in parts})

    rows = []
    for budget in budgets:
        prompt, included, _ = resident.build_pack(
            root, files, task, resident.WINDOW_DEFAULT, max_total_tokens=budget
        )
        tokens = sum(f.tokens for f in included)
        zone = resident.zone_for(tokens, resident.WINDOW_DEFAULT)
        rows.append(
            {
                "budget": budget,
                "files": len(included),
                "tokens": tokens,
                "coverage": round(tokens / total * 100, 1) if total else 0.0,
                "est_input": resident.estimate_tokens(prompt),
                "zone": zone.name,
            }
        )

    out = [
        f"# Dose: {payload.get('repo')}",
        "",
        f"- Files: {len(files)} text files, ~{resident.fmt_tokens(total)} tokens total",
        f"- Task: {task.strip() or '(none -- the working set is the task)'}",
        f"- Window: {resident.fmt_tokens(resident.WINDOW_DEFAULT)} tokens",
        "",
        "| Budget | Files | ~Tokens | Coverage | Est. input | Zone |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        out.append(
            f"| {resident.fmt_tokens(row['budget'])} | {row['files']} | "
            f"{resident.fmt_tokens(row['tokens'])} | {row['coverage']}% | "
            f"{resident.fmt_tokens(row['est_input'])} | {row['zone']} |"
        )
    out += [
        "",
        "Without a key this measures what each budget can see (coverage), not recall.",
    ]
    return {"text": "\n".join(out)}


def _calibration_key(repo: str) -> Path | None:
    """The bundled key for a calibration fixture, never a caller-supplied path."""
    if not repo.startswith("calibration/"):
        return None
    keys = (REPO_ROOT / "calibration" / "keys").resolve()
    target = (keys / f"{repo.rsplit('/', 1)[-1]}.md").resolve()
    try:
        target.relative_to(keys)
    except ValueError:
        return None
    return target if target.is_file() else None


def demo_verify(payload: dict) -> dict:
    repo = payload.get("repo")
    root = resolve_demo_repo(repo)
    answer = payload.get("answer")
    if not isinstance(answer, str):
        raise ApiError(400, "answer must be a string")
    if len(answer) > ANSWER_CAP:
        raise ApiError(400, f"answer must be at most {ANSWER_CAP} characters")

    citation_rows = resident.check_citations(root, answer)
    quote_rows = resident.check_quotes(root, answer)
    citations = {
        "checked": len(citation_rows),
        "ok": sum(1 for r in citation_rows if r["status"] == "ok"),
        "bad": sum(1 for r in citation_rows if r["status"] != "ok"),
    }
    quotes = {
        "checked": len(quote_rows),
        "ok": sum(1 for r in quote_rows if r["status"] == "ok"),
        "bad": sum(1 for r in quote_rows if r["status"] != "ok"),
    }

    out = [
        f"# Verify: {repo}",
        "",
        f"Citations: {citations['checked']} checked, {citations['ok']} ok, {citations['bad']} bad",
    ]
    for row in [r for r in citation_rows if r["status"] != "ok"][:20]:
        out.append(f"- [BAD] {row['path']}:{row['start']} -- {row['status']}")
    out.append("")
    out.append(f"Quotes: {quotes['checked']} checked, {quotes['ok']} ok, {quotes['bad']} not near")
    for row in [r for r in quote_rows if r["status"] != "ok"][:20]:
        out.append(f"- [QUOTE] {row['path']}:{row['line']} -- {row['quote']}")

    key = _calibration_key(repo)
    if key is not None:
        facts = score_run.parse_key(key.read_text(encoding="utf-8", errors="replace"))
        if facts:
            lexical = score_run.score(facts, answer)
            strict = score_run.score_strict(facts, answer, root)
            lex_ok = sum(1 for r in lexical if r["status"] == "COVERED")
            strict_ok = sum(1 for r in strict if r["status"] == "COVERED")
            out += [
                "",
                f"Calibration key: {len(facts)} facts -- lexical {lex_ok}/{len(facts)}, "
                f"strict {strict_ok}/{len(facts)} (strict needs a grounded verbatim quote)",
            ]
    return {"citations": citations, "quotes": quotes, "text": "\n".join(out)}


def demo_planted() -> dict:
    """The deliberately flawed answer, plus what the verifier should catch in it."""
    try:
        answer = PLANTED_ANSWER_FILE.read_text(encoding="utf-8", errors="replace")[:ANSWER_CAP]
    except OSError:
        raise ApiError(500, "the planted example is not available") from None

    root = resolve_demo_repo(PLANTED_REPO)
    citations = resident.check_citations(root, answer)
    quotes = resident.check_quotes(root, answer)
    found = {
        "citations_bad": sum(1 for row in citations if row["status"] != "ok"),
        "quotes_bad": sum(1 for row in quotes if row["status"] != "ok"),
    }
    if found["citations_bad"] != PLANTED_EXPECT["citations_bad"] or found["quotes_bad"] < PLANTED_EXPECT["quotes_bad"]:
        raise ApiError(500, "the planted example no longer contains its planted defects")
    return {"repo": PLANTED_REPO, "answer": answer, "expect": dict(PLANTED_EXPECT)}


POST_ROUTES = {
    "/api/demo/manifest": demo_manifest,
    "/api/demo/dose": demo_dose,
    "/api/demo/verify": demo_verify,
}


# --------------------------------------------------------------------------- HTTP


def _placeholder_html() -> str:
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Resident Console</title>
<style>body{font:16px/1.6 system-ui,sans-serif;max-width:44rem;margin:4rem auto;padding:0 1.2rem;background:#08111f;color:#e8f2ef}
a{color:#7ee0b8}code{color:#39c0d6}h1{font-weight:600}</style></head>
<body><main><h1>Resident Console</h1>
<p>The console frontend is not built yet. The API is live:</p>
<ul>
<li><a href="/healthz"><code>/healthz</code></a></li>
<li><code>/api/summary</code>, <code>/api/run/&lt;scenario&gt;/&lt;arm&gt;</code>, <code>/api/claims</code></li>
<li><code>/api/demo/repos</code>, <code>/api/demo/planted</code>, <code>/api/demo/manifest</code>, <code>/api/demo/dose</code>, <code>/api/demo/verify</code></li>
</ul></main></body></html>"""


class ConsoleHandler(BaseHTTPRequestHandler):
    server_version = "ResidentConsole/1.0"
    protocol_version = "HTTP/1.1"
    timeout = 30

    _responded = False

    # -- plumbing ---------------------------------------------------------

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))
        sys.stderr.flush()

    def _send_bytes(self, status, body: bytes, content_type: str, head: bool = False, extra=None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            self.send_header("Connection", "close")
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self._responded = True
        if head:
            return
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _send_json(self, status, payload, head: bool = False, extra=None) -> None:
        body = json.dumps(payload).encode("utf-8")
        self._send_bytes(status, body, "application/json", head=head, extra=extra)

    def _send_html(self, html: str, head: bool = False) -> None:
        self._send_bytes(200, html.encode("utf-8"), "text/html; charset=utf-8", head=head)

    def _not_found(self, path: str, head: bool = False) -> None:
        self._send_json(404, {"error": "not found", "path": path}, head=head)

    def _method_not_allowed(self) -> None:
        # A body we do not read would desync the next request on this connection.
        if self.headers.get("Content-Length") or self.headers.get("Transfer-Encoding"):
            self.close_connection = True
        self._send_json(405, {"error": "method not allowed"}, extra={"Allow": "GET, POST, HEAD"})

    def _read_body(self, drain: bool = False) -> bytes:
        encoding = (self.headers.get("Transfer-Encoding") or "").lower()
        if encoding and encoding != "identity":
            self.close_connection = True
            raise ApiError(400, "chunked request bodies are not supported")
        raw = self.headers.get("Content-Length")
        if raw is None:
            return b""
        try:
            length = int(raw)
        except ValueError:
            raise ApiError(400, "invalid Content-Length") from None
        if length < 0:
            raise ApiError(400, "invalid Content-Length")
        if length > MAX_BODY_BYTES:
            if drain:
                remaining = min(length, DRAIN_CAP)
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            self.close_connection = True
            raise ApiError(413, f"request body exceeds {MAX_BODY_BYTES} bytes")
        return self.rfile.read(length)

    def _read_json(self) -> dict:
        body = self._read_body()
        if not body:
            raise ApiError(400, "empty request body; expected a JSON object")
        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(400, f"invalid JSON: {exc}") from None
        if not isinstance(payload, dict):
            raise ApiError(400, "expected a JSON object")
        return payload

    # -- methods ----------------------------------------------------------

    def do_GET(self) -> None:
        self._dispatch(head=False)

    def do_HEAD(self) -> None:
        self._dispatch(head=True)

    def do_POST(self) -> None:
        self._dispatch(head=False)

    def do_PUT(self) -> None:
        self._method_not_allowed()

    def do_PATCH(self) -> None:
        self._method_not_allowed()

    def do_DELETE(self) -> None:
        self._method_not_allowed()

    def do_OPTIONS(self) -> None:
        self._method_not_allowed()

    def _dispatch(self, head: bool) -> None:
        self._responded = False
        try:
            path = unquote(urlsplit(self.path).path)
            if self.command == "POST":
                self._handle_post(path)
            else:
                self._handle_get(path, head)
        except ApiError as exc:
            if not self._responded:
                self._send_json(exc.status, {"error": exc.message}, head=head)
            else:
                self.close_connection = True
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:  # never leak a traceback to the caller
            traceback.print_exc(file=sys.stderr)
            if not self._responded:
                self._send_json(500, {"error": "internal server error"}, head=head)
            else:
                self.close_connection = True

    # -- GET --------------------------------------------------------------

    def _handle_get(self, path: str, head: bool) -> None:
        if path == "/healthz":
            return self._send_json(200, {"ok": True}, head=head)
        if path == "/api/summary":
            return self._send_json(200, summary_payload(), head=head)
        if path == "/api/claims":
            return self._send_json(200, load_claims(), head=head)
        if path == "/api/demo/repos":
            return self._send_json(200, demo_repos(), head=head)
        if path == "/api/demo/planted":
            return self._send_json(200, demo_planted(), head=head)
        if path.startswith("/api/run/"):
            parts = path.split("/")
            if len(parts) != 5 or parts[1] != "api" or parts[2] != "run":
                return self._not_found(path, head=head)
            scenario, arm = parts[3], parts[4]
            target = _run_path(scenario, arm)
            if target is None:
                return self._send_json(404, {"error": "run not found", "scenario": scenario, "arm": arm}, head=head)
            record = _read_json(target)
            if not isinstance(record, dict):
                return self._send_json(404, {"error": "run not readable", "scenario": scenario, "arm": arm}, head=head)
            payload = dict(record)
            payload["answer_text"] = _answer_text(record, scenario, arm)
            return self._send_json(200, payload, head=head)
        if path.startswith("/api/"):
            return self._not_found(path, head=head)

        if path in ("/", "/console"):
            index = STATIC_DIR / "index.html"
            if index.is_file():
                return self._serve_file(index, head=head)
            return self._send_html(_placeholder_html(), head=head)
        if path.startswith("/static/"):
            return self._serve_inside(STATIC_DIR, path[len("/static/"):], head)
        if path.startswith("/charts/"):
            name = path[len("/charts/"):]
            if not name.endswith(".svg") or "/" in name or "\\" in name or name in (".svg",):
                return self._not_found(path, head=head)
            return self._serve_inside(CHARTS_DIR, name, head)
        if path == "/hero.svg":
            return self._serve_file(HERO_FILE, head=head)
        return self._not_found(path, head=head)

    def _serve_inside(self, base: Path, relative: str, head: bool):
        try:
            base_resolved = base.resolve()
            target = (base_resolved / relative).resolve()
            target.relative_to(base_resolved)
        except (OSError, ValueError):
            return self._not_found(f"/{relative}", head=head)
        if not target.is_file():
            return self._not_found(f"/{relative}", head=head)
        return self._serve_file(target, head=head)

    def _serve_file(self, path: Path, head: bool) -> None:
        try:
            data = path.read_bytes()
        except OSError:
            return self._not_found(str(path), head=head)
        suffix = path.suffix.lower()
        content_type = CONTENT_TYPES.get(suffix) or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        self._send_bytes(200, data, content_type, head=head)

    # -- POST -------------------------------------------------------------

    def _handle_post(self, path: str) -> None:
        route = POST_ROUTES.get(path)
        if route is None:
            self._read_body(drain=True)
            return self._not_found(path)
        payload = self._read_json()
        return self._send_json(200, route(payload))


# --------------------------------------------------------------------------- main


def make_server(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), ConsoleHandler)
    server.daemon_threads = True
    return server


def _default_port() -> int:
    try:
        return int(os.environ.get("PORT", "8080"))
    except ValueError:
        return 8080


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="server", description="Resident Console server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=_default_port())
    args = parser.parse_args(argv)

    server = make_server(args.host, args.port)
    host, port = server.server_address[:2]
    print(f"Resident Console on http://{host}:{port} (repo {REPO_ROOT})", file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
