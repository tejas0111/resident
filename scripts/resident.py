#!/usr/bin/env python3
"""resident.py -- whole-repo context tooling for long-context agents.

Stdlib only. Python 3.10+.

Commands:
  manifest ROOT            inventory a repo, plan a load order, check the window
  pack ROOT --task TEXT    build one request containing the whole working set
  zone --tokens N          occupancy, zone, policy and headroom
  check CHECKPOINT.md      validate a checkpoint before resuming
  call --prompt FILE       send a packed prompt to an OpenAI-compatible endpoint
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

VERSION = "0.2.0"
WINDOW_DEFAULT = 4_000_000
CHARS_PER_TOKEN = 4.0
MAX_FILE_BYTES = 8 * 1024 * 1024

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    "dist", "build", "target", ".next", ".nuxt", ".cache", ".idea", ".vscode",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", "coverage", ".tox",
}

MANIFEST_NAMES = {
    "readme.md", "readme.rst", "readme", "skill.md", "package.json",
    "pyproject.toml", "setup.py", "setup.cfg", "cargo.toml", "go.mod",
    "requirements.txt", "makefile", "dockerfile", "compose.yml",
    "docker-compose.yml", "tsconfig.json", "gemfile", "pom.xml",
}

SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore", ".jks", ".kdbx"}
SECRET_NAMES = {
    "id_rsa", "id_ed25519", "id_ecdsa", "credentials", "credentials.json",
    ".netrc", ".npmrc", ".pypirc", "secrets.yaml", "secrets.yml", "secrets.json",
    "service-account.json", ".git-credentials",
}
SECRET_DIRS = {".ssh", ".aws", ".kube", ".docker", ".gnupg", ".azure"}


def secret_like(rel: str) -> bool:
    """Conservative: flag things that usually hold credentials, before packing."""
    parts = [p.lower() for p in rel.split("/") if p]
    if not parts:
        return False
    base = parts[-1]
    if base == ".env" or (base.startswith(".env.") and base != ".env.example"):
        return True
    if base.endswith(".env") and base != ".env.example":
        return True
    if base in SECRET_NAMES or base.startswith("id_rsa"):
        return True
    if Path(base).suffix.lower() in SECRET_SUFFIXES:
        return True
    # A harmless filename inside a credential directory is still a credential.
    return any(p in SECRET_DIRS for p in parts[:-1])


ENTRY_RE = re.compile(
    r"(^|/)(main|index|app|cli|server|entry|__main__|manage)\."
    r"(py|ts|tsx|js|jsx|mjs|go|rs|java|rb|php|sh)$"
)

CITE_EXTS = r"(?:sol|ts|tsx|js|jsx|py|go|rs|java|rb|php|md|json|toml|ya?ml|sh|txt|sql|move|clarity|cs|kt|swift|c|h|cpp|hpp|xml|ini|cfg|env)"
CITE_RE = re.compile(rf"`?([A-Za-z0-9_./-]+\.{CITE_EXTS})(?![A-Za-z0-9])(?::(\d+)(?:-(\d+))?)?`?", re.IGNORECASE)

LANG = {
    ".py": "python", ".ts": "typescript", ".tsx": "tsx", ".js": "javascript",
    ".jsx": "jsx", ".mjs": "javascript", ".json": "json", ".md": "markdown",
    ".sh": "bash", ".bash": "bash", ".zsh": "bash", ".yml": "yaml",
    ".yaml": "yaml", ".toml": "toml", ".rs": "rust", ".go": "go",
    ".java": "java", ".rb": "ruby", ".php": "php", ".sql": "sql",
    ".html": "html", ".css": "css", ".scss": "scss", ".xml": "xml",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".cs": "csharp",
    ".kt": "kotlin", ".swift": "swift", ".sol": "solidity", ".move": "move",
    ".clarity": "clarity", ".tf": "hcl", ".proto": "protobuf", ".ini": "ini",
    ".cfg": "ini", ".txt": "text",
}


# --------------------------------------------------------------------------- model


@dataclass
class FileInfo:
    path: str
    bytes: int
    lines: int
    tokens: int
    ext: str


@dataclass
class Zone:
    name: str
    pct: float
    policy: str


def estimate_tokens(text: str) -> int:
    """Cheap token estimate. Good enough for planning; never a billing number."""
    return max(1, int(len(text) / CHARS_PER_TOKEN))


def fmt_tokens(n: float) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(int(n))


def zone_for(tokens: int, window: int) -> Zone:
    pct = (tokens / window * 100.0) if window else 0.0
    if pct < 40:
        return Zone("Green", pct, "Load freely. Explore; the window is not the constraint yet.")
    if pct < 65:
        return Zone("Amber", pct, "Stop exploratory reads. Batch every remaining question into one pass.")
    if pct <= 85:
        return Zone("Red", pct, "Write a checkpoint now. Evict tool noise only; keep source, corrections, invariants.")
    return Zone("Black", pct, "No new source. Finish the current edit, checkpoint, then re-hydrate deliberately.")


# --------------------------------------------------------------------------- files


def _git_paths(root: Path) -> list[Path] | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    names = [n for n in proc.stdout.decode("utf-8", "replace").split("\0") if n]
    return [root / n for n in names]


def _walk_paths(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            yield Path(dirpath) / name


def _excluded(rel: str, patterns: list[str]) -> bool:
    base = rel.rsplit("/", 1)[-1]
    for pat in patterns:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(base, pat):
            return True
        if rel == pat or rel.startswith(pat.rstrip("/") + "/"):
            return True
    return False


def collect_files(root: Path, excludes: list[str] | None = None) -> tuple[list[FileInfo], list[tuple[str, str]]]:
    root = Path(root).resolve()
    excludes = excludes or []
    files: list[FileInfo] = []
    skipped: list[tuple[str, str]] = []

    git_files = _git_paths(root)
    paths = git_files if git_files is not None else _walk_paths(root)
    for path in paths:
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            continue
        if not path.is_file():
            continue
        try:
            path.resolve().relative_to(root)
        except (OSError, ValueError):
            skipped.append((rel, "symlink outside root"))
            continue
        if _excluded(rel, excludes):
            continue
        try:
            size = path.stat().st_size
        except OSError:
            skipped.append((rel, "unreadable"))
            continue
        if size > MAX_FILE_BYTES:
            skipped.append((rel, f"larger than {MAX_FILE_BYTES} bytes"))
            continue
        try:
            data = path.read_bytes()
        except OSError:
            skipped.append((rel, "unreadable"))
            continue
        if b"\0" in data[:8192]:
            skipped.append((rel, "binary"))
            continue
        text = data.decode("utf-8", "replace")
        files.append(
            FileInfo(
                path=rel,
                bytes=size,
                lines=len(text.splitlines()),
                tokens=estimate_tokens(text),
                ext=path.suffix.lower() or "[none]",
            )
        )

    files.sort(key=lambda f: f.path)
    return files, skipped


# --------------------------------------------------------------------------- manifest


def suggest_load_order(files: list[FileInfo]) -> list[FileInfo]:
    def bucket(f: FileInfo) -> int:
        name = f.path.lower()
        base = name.rsplit("/", 1)[-1]
        if base in MANIFEST_NAMES:
            return 0
        if ENTRY_RE.search(name):
            return 1
        if "/tests/" in name or "/test/" in name or base.startswith("test_") or base.endswith("_test.py"):
            return 3
        return 2

    groups: dict[int, list[FileInfo]] = {}
    for f in files:
        groups.setdefault(bucket(f), []).append(f)
    order: list[FileInfo] = []
    for b in sorted(groups):
        order.extend(sorted(groups[b], key=lambda f: f.path))
    return order


def safe_path(s: str) -> str:
    """A path is data, not markup: never let it break a fence, heading or table."""
    return s.replace("`", "'").replace("|", "/").replace("\n", " ").replace("\r", " ")


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |"]
    out.append("| " + " | ".join("---" for _ in headers) + " |")
    for row in rows:
        out.append("| " + " | ".join(row) + " |")
    return out


def render_manifest(root: Path, files: list[FileInfo], skipped: list[tuple[str, str]], window: int) -> str:
    total_tokens = sum(f.tokens for f in files)
    total_bytes = sum(f.bytes for f in files)
    zone = zone_for(total_tokens, window)

    out = [f"# Resident manifest: `{root}`", ""]
    out.append(f"- Files: {len(files)} text files" + (f" ({len(skipped)} skipped)" if skipped else ""))
    out.append(f"- Size: {total_bytes / 1_000_000:.2f} MB, ~{fmt_tokens(total_tokens)} tokens")
    out.append(f"- Window: {fmt_tokens(window)} tokens -> {zone.pct:.1f}% ({zone.name})")
    out.append(f"- Policy: {zone.policy}")
    out.append("")

    by_ext: dict[str, list[FileInfo]] = {}
    for f in files:
        by_ext.setdefault(f.ext, []).append(f)
    ext_rows = []
    for ext, group in sorted(by_ext.items(), key=lambda kv: -sum(f.tokens for f in kv[1]))[:15]:
        tokens = sum(f.tokens for f in group)
        ext_rows.append([ext, str(len(group)), fmt_tokens(tokens), f"{tokens / total_tokens * 100:.1f}%" if total_tokens else "0%"])
    out += ["## By extension", ""] + _table(["Ext", "Files", "~Tokens", "Share"], ext_rows) + [""]

    by_dir: dict[str, list[FileInfo]] = {}
    for f in files:
        top = f.path.split("/", 1)[0] if "/" in f.path else "(root)"
        by_dir.setdefault(top, []).append(f)
    dir_rows = []
    for name, group in sorted(by_dir.items(), key=lambda kv: -sum(f.tokens for f in kv[1]))[:20]:
        tokens = sum(f.tokens for f in group)
        dir_rows.append([name, str(len(group)), fmt_tokens(tokens), f"{tokens / total_tokens * 100:.1f}%" if total_tokens else "0%"])
    out += ["## By directory", ""] + _table(["Directory", "Files", "~Tokens", "Share"], dir_rows) + [""]

    out += ["## Largest files", ""]
    out += _table(
        ["File", "Lines", "~Tokens"],
        [[f"`{safe_path(f.path)}`", str(f.lines), fmt_tokens(f.tokens)] for f in sorted(files, key=lambda f: -f.tokens)[:15]],
    ) + [""]

    order = suggest_load_order(files)
    out += ["## Suggested load order", "", "Manifests and READMEs first, then entry points, then source, then tests.", ""]
    for i, f in enumerate(order[:25], 1):
        out.append(f"{i}. `{safe_path(f.path)}` -- {fmt_tokens(f.tokens)} tokens")
    if len(order) > 25:
        out.append(f"... and {len(order) - 25} more files.")
    out.append("")

    if skipped:
        out += ["## Skipped", ""]
        for rel, reason in skipped[:15]:
            out.append(f"- `{rel}` -- {reason}")
        if len(skipped) > 15:
            out.append(f"- ... and {len(skipped) - 15} more.")
        out.append("")

    return "\n".join(out)


# --------------------------------------------------------------------------- map / split


def build_map(files: list[FileInfo], root: Path, window: int) -> str:
    """A REPO_MAP.md skeleton from the manifest: modules, entries, hotspots, placeholders."""
    total = sum(f.tokens for f in files)
    zone = zone_for(total, window)
    mode = "resident" if zone.pct < 90 else "selective"
    order = suggest_load_order(files)

    dirs: dict[str, list[FileInfo]] = {}
    for f in files:
        top = f.path.split("/", 1)[0] if "/" in f.path else "(root)"
        dirs.setdefault(top, []).append(f)
    entries = [f for f in files if ENTRY_RE.search(f.path.lower())]
    manifests = [f for f in files if f.path.lower().rsplit("/", 1)[-1] in MANIFEST_NAMES]

    out = [
        f"# Repo map: `{root.name}`",
        "",
        "- Snapshot: <commit>",
        f"- Mode: {mode}",
        f"- Resident set: {len(files)} files, ~{fmt_tokens(total)} tokens ({zone.pct:.1f}% of {fmt_tokens(window)})",
        "- Map updated: <when>",
        "",
        "## Modules",
        "",
    ]
    rows = []
    for name, group in sorted(dirs.items(), key=lambda kv: -sum(f.tokens for f in kv[1])):
        tops = [f.path for f in group if ENTRY_RE.search(f.path.lower())][:3]
        anchor = tops[0] if tops else max(group, key=lambda f: f.tokens).path
        rows.append([name, str(len(group)), fmt_tokens(sum(f.tokens for f in group)), f"`{anchor}`"])
    out += _table(["Module", "Files", "~Tokens", "Anchor"], rows)

    out += ["", "## Entry points", ""]
    if entries:
        out += _table(["Entry", "~Tokens"], [[f"`{safe_path(f.path)}`", fmt_tokens(f.tokens)] for f in entries[:20]])
    else:
        out.append("- None matched by name; list them by hand from the framework in use.")

    out += ["", "## Manifests", ""]
    if manifests:
        out += [f"- `{safe_path(f.path)}`" for f in manifests]
    else:
        out.append("- None found.")

    out += [
        "",
        "## Invariants",
        "",
        "| ID | Statement | Evidence | Checked by |",
        "| --- | --- | --- | --- |",
        "| INV-1 | <what must always be true> | `path:line` | test / command |",
        "| INV-2 | <...> | `path:line` | test / command |",
        "",
        "Every invariant needs `path:line` evidence. No evidence, no invariant.",
        "",
        "## Risk hotspots",
        "",
    ]
    risky = [f for f in files if re.search(r"(auth|acl|token|payment|admin|migration|config|secret)", f.path.lower())]
    for f in sorted(risky, key=lambda f: -f.tokens)[:10]:
        out.append(f"- `{safe_path(f.path)}` -- {fmt_tokens(f.tokens)} tokens; <why it is risky>")
    for f in sorted(files, key=lambda f: -f.tokens)[:5]:
        out.append(f"- `{safe_path(f.path)}` -- largest file ({fmt_tokens(f.tokens)} tokens)")

    out += [
        "",
        "## Archive index (selective mode)",
        "",
        "| Path | One line | Load when |",
        "| --- | --- | --- |",
        "|  |  |  |",
        "",
        "## Open questions",
        "",
        "- Q1:",
        "",
        "## Suggested load order",
        "",
    ]
    out += [f"{i}. `{safe_path(f.path)}` -- {fmt_tokens(f.tokens)}" for i, f in enumerate(order[:20], 1)]
    out.append("")
    return "\n".join(out)


def split_files(files: list[FileInfo], parts: int) -> tuple[list[list[FileInfo]], list[int]]:
    """Greedy balance by token weight: largest file first into the least-loaded part."""
    bins: list[list[FileInfo]] = [[] for _ in range(max(1, parts))]
    loads = [0] * len(bins)
    for f in sorted(files, key=lambda f: (-f.tokens, f.path)):
        i = loads.index(min(loads))
        bins[i].append(f)
        loads[i] += f.tokens
    return [sorted(b, key=lambda f: f.path) for b in bins], loads


OUTPUT_CONTRACT = [
    "## Output contract",
    "",
    "1. Answer the mission directly first.",
    "2. Cite every claim with a file and line range.",
    "3. List anything you could not read or could not find.",
    "4. Mark inferences as inferences.",
    "5. If the mission needs a change, give a minimal patch plan before code.",
    "",
]

# --------------------------------------------------------------------------- pack


def _fence(text: str) -> str:
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def _lang(ext: str) -> str:
    return LANG.get(ext, "")


def build_pack(
    root: Path,
    files: list[FileInfo],
    task: str,
    window: int,
    max_file_tokens: int = 0,
    max_total_tokens: int = 0,
    include_secrets: bool = False,
    focus: str = "",
    cache_order: bool = False,
    line_numbers: bool = False,
) -> tuple[str, list[FileInfo], list[FileInfo]]:
    order = suggest_load_order(files)
    included: list[FileInfo] = []
    dropped: list[FileInfo] = []
    budget_dropped: list[FileInfo] = []
    secret_files: list[FileInfo] = []
    running = 0
    for f in order:
        if not include_secrets and secret_like(f.path):
            secret_files.append(f)
            continue
        if max_file_tokens and f.tokens > max_file_tokens:
            dropped.append(f)
            continue
        if max_total_tokens and running + f.tokens > max_total_tokens:
            budget_dropped.append(f)
            continue
        included.append(f)
        running += f.tokens

    total = sum(f.tokens for f in included)

    mission = [
        "## Mission",
        "",
        task.strip() or "(no task given -- explore the working set and report what matters)",
        "",
    ]
    out: list[str] = [
        "# Resident request",
        "",
        "You are working on a whole artifact, not fragments of it. Everything below is the working set.",
        "",
    ] + ([] if cache_order else mission) + [
        "## Operating rules",
        "",
        "- The working set is already here. Do not ask for files that are present.",
        "- Cite claims as `path:line` or `path:start-end`.",
        *(
            ["- Every source line is prefixed with its line number as `NNNN|text`; cite those numbers."]
            if line_numbers else []
        ),
        "- Never edit from memory: quote the source you are changing.",
        "- Separate facts from inferences and mark inferences.",
        "- If something is missing, say what and why it matters.",
        "",
        "## Working set",
        "",
        f"- {len(included)} files, ~{fmt_tokens(total)} tokens of source text",
    ]
    if dropped:
        out.append(f"- {len(dropped)} files omitted by --max-file-tokens")
    if budget_dropped:
        out.append(f"- {len(budget_dropped)} files omitted by --max-total-tokens")
    if secret_files:
        out.append(f"- {len(secret_files)} secret-like files excluded (use --include-secrets to override)")
    out += ["", "## Repository map", ""]
    out += _table(
        ["File", "Lines", "~Tokens"],
        [[f"`{safe_path(f.path)}`", str(f.lines), fmt_tokens(f.tokens)] for f in included],
    )
    out += ["", "## Files", ""]

    root = Path(root).resolve()
    for f in included:
        try:
            target = (root / f.path).resolve()
            target.relative_to(root)
            text = target.read_text(encoding="utf-8", errors="replace")
        except ValueError:
            out.append(f"### `{safe_path(f.path)}`")
            out.append("")
            out.append("(outside root)")
            out.append("")
            continue
        except OSError:
            out.append(f"### `{safe_path(f.path)}`")
            out.append("")
            out.append("(unreadable)")
            out.append("")
            continue
        fence = _fence(text)
        lang = _lang(f.ext)
        out.append(f"### `{safe_path(f.path)}`")
        out.append("")
        out.append(fence + lang)
        body = text.rstrip("\n")
        if line_numbers:
            body = "\n".join(f"{i}|{ln}" for i, ln in enumerate(body.splitlines(), 1))
        out.append(body)
        out.append(fence)
        out.append("")

    if focus.strip():
        out += [
            "## Focus for this pass",
            "",
            focus.strip(),
            "",
            "Cross-check this focus against the whole working set, not only its own files.",
            "",
        ]

    if cache_order:
        out += mission
    out += OUTPUT_CONTRACT
    return "\n".join(out), included, secret_files


# --------------------------------------------------------------------------- checkpoint


REQUIRED_FIELDS = ["MISSION", "OCCUPANCY", "RESIDENT SET", "DECISIONS", "INVARIANTS", "EVIDENCE", "OPEN", "NEXT"]
_NUM = r"(\d[\d,]*(?:\.\d+)?)\s*([kKmM]?)"


def _mult(suffix: str) -> float:
    return {"": 1.0, "k": 1_000.0, "m": 1_000_000.0}[suffix.lower()]


def parse_occupancy(text: str) -> tuple[int, int] | None:
    m = re.search(rf"OCCUPANCY[:\s]+~?{_NUM}\s*(?:/|of)\s*~?{_NUM}", text, re.IGNORECASE)
    if not m:
        return None
    used = float(m.group(1).replace(",", "")) * _mult(m.group(2))
    window = float(m.group(3).replace(",", "")) * _mult(m.group(4))
    if window <= 0:
        return None
    return int(used), int(window)


def check_checkpoint(text: str, window_override: int | None = None) -> tuple[list[str], list[str], tuple[int, int] | None]:
    present: dict[str, str] = {}
    for line in text.splitlines():
        norm = line.strip().lstrip("-*# ").strip()
        if ":" not in norm:
            continue
        field = norm.split(":", 1)[0].strip().upper()
        for req in REQUIRED_FIELDS:
            if field == req or field.startswith(req + " "):
                present.setdefault(req, line.strip())
    missing = [r for r in REQUIRED_FIELDS if r not in present]
    occupancy = parse_occupancy(text)
    if occupancy and window_override:
        occupancy = (occupancy[0], window_override)
    return missing, list(present), occupancy


# --------------------------------------------------------------------------- citations


def extract_citations(text: str) -> list[tuple[str, int | None, int | None]]:
    """Unique path[:line[-end]] citations, in first-seen order."""
    out: list[tuple[str, int | None, int | None]] = []
    for m in CITE_RE.finditer(text):
        item = (m.group(1), int(m.group(2)) if m.group(2) else None, int(m.group(3)) if m.group(3) else None)
        if item not in out:
            out.append(item)
    return out


def check_citations(root: Path, text: str) -> list[dict]:
    """Every cited path must exist under root and every cited line must be in range."""
    root = root.resolve()
    rows: list[dict] = []
    for path, start, end in extract_citations(text):
        if start is None:
            continue  # only line-anchored citations are claims about location
        row: dict = {"path": path, "start": start, "end": end, "status": "ok", "file_lines": None}
        try:
            target = (root / path).resolve()
            target.relative_to(root)
        except (ValueError, OSError):
            row["status"] = "outside root"
            rows.append(row)
            continue
        if not target.is_file():
            row["status"] = "missing"
            rows.append(row)
            continue
        try:
            n = len(target.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            row["status"] = "unreadable"
            rows.append(row)
            continue
        row["file_lines"] = n
        if start < 1 or start > n or (end is not None and (end < start or end > n)):
            row["status"] = f"line out of range (file has {n})"
        rows.append(row)
    return rows


QUOTE_RE = re.compile(r"`([^`\n]{16,})`")


def _fenced_blocks(lines: list[str]) -> list[tuple[int, int, str]]:
    """(start index, end index, text) for each fenced code block, 0-based."""
    blocks = []
    i = 0
    while i < len(lines):
        m = re.match(r"\s*`{3,}", lines[i])
        if not m:
            i += 1
            continue
        fence = m.group(0).strip()
        j = i + 1
        while j < len(lines) and not lines[j].strip().startswith(fence[0] * len(fence)):
            j += 1
        blocks.append((i, j, "\n".join(lines[i + 1 : j])))
        i = j + 1
    return blocks


ATOM_RE = re.compile(r"`([^`\n]{4,})`")


def check_atoms(root: Path, text: str) -> list[dict]:
    """Every backticked atom on a cited line must appear in the file that line cites."""
    root = root.resolve()
    rows: list[dict] = []
    for answer_line, line in enumerate(text.splitlines(), 1):
        cites = [(m.group(1), int(m.group(2))) for m in CITE_RE.finditer(line) if m.group(2)]
        if len(cites) != 1:
            continue
        path, start = cites[0]
        target = root / path
        if not target.is_file():
            continue
        body = target.read_text(encoding="utf-8", errors="replace")
        for atom in ATOM_RE.findall(line):
            a = atom.strip()
            if CITE_RE.fullmatch(a) or a.startswith(("http://", "https://")):
                continue
            rows.append({"answer_line": answer_line, "path": path, "line": start, "atom": a,
                         "status": "supported" if a in body else "not-in-cited-file"})
    return rows


def check_admissibility(prompt: str, answer: str) -> list[dict]:
    """A citation can be valid (the line exists) and still inadmissible: the file was
    never resident in the request the model saw. Only the packed request can tell."""
    resident_paths = set(re.findall(r"^### `([^`]+)`", prompt, re.MULTILINE))
    rows: list[dict] = []
    for path, start, end in extract_citations(answer):
        if start is None:
            continue
        rows.append({"path": path, "start": start, "end": end, "resident": path in resident_paths})
    return rows


def check_load_bearing(root: Path, text: str) -> list[dict]:
    """Is a quoted citation unique to the file it cites? Only a whole-repo view can tell.

    A citation is load-bearing when the quoted evidence appears in the cited file and
    nowhere else. If three files contain the same string, the citation does not identify
    its source -- the answer could have come from any of them.
    """
    root = root.resolve()
    files, _ = collect_files(root)
    contents = {}
    for f in files:
        contents[f.path] = " ".join((root / f.path).read_text(encoding="utf-8", errors="replace").split())
    rows: list[dict] = []
    for answer_line, line in enumerate(text.splitlines(), 1):
        cites = [(m.group(1), int(m.group(2))) for m in CITE_RE.finditer(line) if m.group(2)]
        if len(cites) != 1:
            continue
        path, start = cites[0]
        for quote in QUOTE_RE.findall(line):
            q = " ".join(quote.split())
            if len(q) < 16 or CITE_RE.fullmatch(q):
                continue
            holders = [p for p, body in contents.items() if q in body]
            rows.append({
                "answer_line": answer_line, "path": path, "line": start,
                "quote": q[:80], "holders": holders,
                "status": "unique" if holders == [path] else ("missing" if not holders else "ambiguous"),
            })
    return rows


def check_quotes(root: Path, text: str, window: int = 15) -> list[dict]:
    """Backticked quotes -- inline, or a fenced block just below the citation -- on a
    line with exactly one citation must appear near that line.

    This is the field's best defense against a confident answer with invented evidence:
    a quote that is not in the cited file is not evidence.
    """
    root = root.resolve()
    lines_all = text.splitlines()
    blocks = _fenced_blocks(lines_all)
    rows: list[dict] = []
    for answer_line, line in enumerate(lines_all, 1):
        cites = [
            (m.group(1), int(m.group(2)), int(m.group(3)) if m.group(3) else None)
            for m in CITE_RE.finditer(line)
            if m.group(2)
        ]
        if len(cites) != 1:
            continue
        path, start, _ = cites[0]
        try:
            target = (root / path).resolve()
            target.relative_to(root)
        except (ValueError, OSError):
            continue
        if not target.is_file():
            continue
        try:
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        span = " ".join(lines[max(0, start - 1 - window) : start + window])
        span_norm = " ".join(span.split())

        candidates = [(q, "inline") for q in QUOTE_RE.findall(line)]
        for bstart, _, btext in blocks:
            if answer_line - 1 <= bstart <= answer_line + 3:
                longest = max((ln.strip() for ln in btext.splitlines()), key=len, default="")
                if longest:
                    candidates.append((longest, "block"))

        seen: set[str] = set()
        for quote, kind in candidates:
            q = " ".join(quote.split())
            if q in seen or len(q) < 16 or CITE_RE.fullmatch(q) or "..." in q:
                continue
            seen.add(q)
            probe = q.rstrip(".")
            rows.append(
                {
                    "answer_line": answer_line,
                    "path": path,
                    "line": start,
                    "quote": q[:80],
                    "kind": kind,
                    "status": "ok" if probe in span_norm else "quote-not-near",
                }
            )
    return rows


# --------------------------------------------------------------------------- commands


def cmd_manifest(args: argparse.Namespace) -> int:
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    files, skipped = collect_files(root, args.exclude)
    if args.json:
        payload = {
            "root": str(root.resolve()),
            "window": args.window,
            "totals": {
                "files": len(files),
                "bytes": sum(f.bytes for f in files),
                "tokens": sum(f.tokens for f in files),
            },
            "zone": asdict(zone_for(sum(f.tokens for f in files), args.window)),
            "files": [asdict(f) for f in files],
            "skipped": [{"path": p, "reason": r} for p, r in skipped],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(render_manifest(root.resolve(), files, skipped, args.window))
    return 0


def cmd_map(args: argparse.Namespace) -> int:
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    files, _ = collect_files(root, args.exclude)
    if not files:
        print("error: no text files found", file=sys.stderr)
        return 2
    text = build_map(files, root.resolve(), args.window)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)
    return 0


def cmd_split(args: argparse.Namespace) -> int:
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    files, _ = collect_files(root, args.exclude)
    if not files:
        print("error: no text files found", file=sys.stderr)
        return 2
    bins, loads = split_files(files, args.parts)
    total = sum(loads)
    for i, (group, load) in enumerate(zip(bins, loads), 1):
        share = (load / total * 100) if total else 0.0
        print(f"part {i:02d}: {len(group):4d} files  ~{fmt_tokens(load):>6} tokens  ({share:.1f}%)")
    if args.out_dir:
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        for i, group in enumerate(bins, 1):
            (out / f"part-{i:02d}.txt").write_text("\n".join(f.path for f in group) + "\n", encoding="utf-8")
        print(f"wrote {len(bins)} file lists to {out}")
    return 0


def cmd_pack(args: argparse.Namespace) -> int:
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    files, skipped = collect_files(root, args.exclude)
    include_from = getattr(args, "include_from", None)
    if include_from:
        wanted = {
            ln.strip() for ln in Path(include_from).read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        }
        present = {f.path for f in files}
        files = [f for f in files if f.path in wanted]
        missing = sorted(wanted - present)
        print(
            f"include-from: {len(files)} of {len(wanted)} requested file(s) selected"
            + (f"; missing: {', '.join(missing[:5])}" + (" ..." if len(missing) > 5 else "") if missing else ""),
            file=sys.stderr,
        )
    if not files:
        print("error: no text files found", file=sys.stderr)
        return 2
    prompt, included, secret_files = build_pack(
        root.resolve(),
        files,
        args.task,
        args.window,
        args.max_file_tokens,
        args.max_total_tokens,
        args.include_secrets,
        args.focus,
        args.cache_order,
        getattr(args, "line_numbers", False),
    )
    request_tokens = estimate_tokens(prompt)
    zone = zone_for(request_tokens, args.window)

    if skipped:
        reasons: dict[str, int] = {}
        for _, why in skipped:
            reasons[why] = reasons.get(why, 0) + 1
        detail = ", ".join(f"{n} {why}" for why, n in sorted(reasons.items()))
        print(f"warning: skipped {len(skipped)} file(s): {detail}", file=sys.stderr)
    if secret_files:
        names = ", ".join(f.path for f in secret_files[:10])
        more = " ..." if len(secret_files) > 10 else ""
        print(
            f"warning: excluded {len(secret_files)} secret-like file(s): {names}{more} "
            "(use --include-secrets to override)",
            file=sys.stderr,
        )

    if request_tokens > args.window and not args.force:
        print(
            f"error: packed request is ~{fmt_tokens(request_tokens)} tokens, over the {fmt_tokens(args.window)} window. "
            "Use --exclude, --max-file-tokens, selective residency, or --force.",
            file=sys.stderr,
        )
        return 2

    if args.receipt:
        file_rows = []
        for f in included:
            data = (root / f.path).read_bytes()
            file_rows.append({"path": f.path, "tokens": f.tokens, "sha256": hashlib.sha256(data).hexdigest()})
        prefix_src = "\n".join(f"{r['path']}\0{r['sha256']}" for r in file_rows)
        receipt = {
            "schema": "resident-prefix-v1",
            "prefix_sha256": hashlib.sha256(prefix_src.encode()).hexdigest(),
            "prefix_tokens": sum(r["tokens"] for r in file_rows),
            "mission_sha256": hashlib.sha256(args.task.encode()).hexdigest(),
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "prompt_tokens": request_tokens,
            "cache_order": args.cache_order,
            "window": args.window,
            "zone": zone.name,
            "files": file_rows,
        }
        rp = Path(args.receipt)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(prompt, encoding="utf-8")
        print(
            f"packed {len(included)} files, ~{fmt_tokens(request_tokens)} tokens ({zone.pct:.1f}% of window, {zone.name}) -> {args.out}",
            file=sys.stderr,
        )
    else:
        print(prompt)
        print(
            f"packed {len(included)} files, ~{fmt_tokens(request_tokens)} tokens ({zone.pct:.1f}% of window, {zone.name})",
            file=sys.stderr,
        )
    return 0


def cmd_zone(args: argparse.Namespace) -> int:
    zone = zone_for(args.tokens, args.window)
    print(f"Occupancy: {fmt_tokens(args.tokens)} / {fmt_tokens(args.window)} ({zone.pct:.1f}%)")
    print(f"Zone:      {zone.name}")
    print(f"Policy:    {zone.policy}")
    print(f"Headroom:  {fmt_tokens(max(0, args.window - args.tokens))} tokens")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(f"error: no such file: {path}", file=sys.stderr)
        return 2
    text = path.read_text(encoding="utf-8", errors="replace")
    missing, present, occupancy = check_checkpoint(text, args.window)

    print(f"Checkpoint: {path}")
    if occupancy:
        used, window = occupancy
        zone = zone_for(used, window)
        print(f"Occupancy:  {fmt_tokens(used)} / {fmt_tokens(window)} ({zone.pct:.1f}%) -> {zone.name}")
        print(f"Policy:     {zone.policy}")
    else:
        print("Occupancy:  not found (expected e.g. 'Occupancy: 1.8M / 4M')")
    for req in REQUIRED_FIELDS:
        mark = "x" if req in present else " "
        print(f"[{mark}] {req}")

    if missing:
        print(f"FAIL: {len(missing)} required field(s) missing: {', '.join(missing)}")
        return 1
    if occupancy is None:
        print("FAIL: occupancy line missing or unparseable (expected e.g. 'Occupancy: 1.8M / 4M')")
        return 1
    print("PASS: checkpoint has every resume field.")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(f"error: no such file: {path}", file=sys.stderr)
        return 2
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    text = path.read_text(encoding="utf-8", errors="replace")
    rows = check_citations(root, text)
    bad = [r for r in rows if r["status"] != "ok"]
    quote_rows = check_quotes(root, text) if args.quotes else []
    quote_bad = [q for q in quote_rows if q["status"] != "ok"]
    lb_rows = check_load_bearing(root, text) if args.load_bearing else []
    lb_bad = [r for r in lb_rows if r["status"] != "unique"]
    adm_rows = check_admissibility(Path(args.prompt).read_text(encoding="utf-8", errors="replace"), text) if args.prompt else []
    adm_bad = [r for r in adm_rows if not r["resident"]]
    atom_rows = check_atoms(root, text) if args.atoms else []
    atom_bad = [r for r in atom_rows if r["status"] != "supported"]
    if args.sarif:
        print(json.dumps(to_sarif(bad), indent=2))
        return 0 if not bad else 1
    if args.github:
        for r in bad:
            print(f"::error file={r['path']},line={r['start'] or 1}::{r['status']}")
        print(f"::notice::checked {len(rows)} citations: {len(rows) - len(bad)} ok, {len(bad)} bad")
        return 0 if not bad else 1
    if args.json:
        payload = {"total": len(rows), "ok": len(rows) - len(bad), "bad": len(bad), "rows": rows}
        if args.quotes:
            payload["quotes"] = {"total": len(quote_rows), "bad": len(quote_bad), "rows": quote_rows}
        print(json.dumps(payload, indent=2))
    else:
        for r in bad:
            loc = f"{r['path']}:{r['start']}" if r["start"] is not None else r["path"]
            print(f"[BAD] {loc} -- {r['status']}")
        print(f"checked {len(rows)} citations: {len(rows) - len(bad)} ok, {len(bad)} bad")
        if args.quotes:
            for q in quote_bad:
                print(f"[QUOTE] {q['path']}:{q['line']} (answer line {q['answer_line']}) -- not near: {q['quote']}")
            print(f"checked {len(quote_rows)} quotes: {len(quote_rows) - len(quote_bad)} ok, {len(quote_bad)} not near")
        if args.load_bearing:
            for r in lb_bad:
                print(f"[{r['status'].upper()}] {r['path']}:{r['line']} -- also in {r['holders'][:4] or 'no file'}: {r['quote']}")
            print(f"checked {len(lb_rows)} quotes for uniqueness: {len(lb_rows) - len(lb_bad)} unique, {len(lb_bad)} not")
        if args.prompt:
            for r in adm_bad:
                print(f"[INADMISSIBLE] {r['path']}:{r['start']} -- not resident in the request")
            print(f"checked {len(adm_rows)} citations for admissibility: {len(adm_rows) - len(adm_bad)} resident, {len(adm_bad)} not")
        if args.atoms:
            for r in atom_bad:
                print(f"[ATOM] {r['path']}:{r['line']} -- `{r['atom']}` is not in the cited file")
            print(f"checked {len(atom_rows)} atoms: {len(atom_rows) - len(atom_bad)} supported, {len(atom_bad)} not in the cited file")
    return 0 if (not bad and not (args.strict_quotes and quote_bad) and not (args.strict_load_bearing and lb_bad)
                 and not (args.strict_prompt and adm_bad) and not (args.strict_atoms and atom_bad)) else 1


def run_command(root: Path, cmd: str, tail_bytes: int = 2048) -> dict:
    """Run an explicit command and keep exit code, duration and a bounded output tail."""
    started = time.monotonic()
    proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, errors="replace")
    duration = time.monotonic() - started
    combined = (proc.stdout or "") + (proc.stderr or "")
    return {
        "cmd": cmd,
        "root": str(root),
        "exit": proc.returncode,
        "duration_s": round(duration, 3),
        "tail": combined[-tail_bytes:] if tail_bytes > 0 else "",
    }


def cmd_run(args: argparse.Namespace) -> int:
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    result = run_command(root.resolve(), args.cmd, args.tail)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "cmd.txt").write_text(args.cmd + "\n", encoding="utf-8")
        (out / "tail.txt").write_text(result["tail"], encoding="utf-8")
        (out / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"exit {result['exit']} in {result['duration_s']}s -> {out}")
    else:
        print(result["tail"])
    return 0 if result["exit"] == 0 else 1


def cmd_call(args: argparse.Namespace) -> int:
    prompt_path = Path(args.prompt)
    if not prompt_path.is_file():
        print(f"error: no such file: {prompt_path}", file=sys.stderr)
        return 2
    base = args.base_url or os.environ.get("SUBQ_BASE_URL")
    if args.dry_run:
        text = prompt_path.read_text(encoding="utf-8")
        tokens = estimate_tokens(text)
        zone = zone_for(tokens, WINDOW_DEFAULT)
        model = args.model or os.environ.get("SUBQ_MODEL", "subq-savant-1.4")
        print(f"dry run: would POST {(base or '(set SUBQ_BASE_URL)').rstrip('/')}/chat/completions")
        print(f"  model:  {model}")
        print(f"  prompt: {len(text)} chars, ~{tokens} tokens")
        print(f"  window: {zone.pct:.1f}% of 4M ({zone.name})")
        print(f"  cost:   ~${tokens / 1_000_000 * 0.10:.2f} at $0.10 per million input tokens")
        return 0
    key = os.environ.get("SUBQ_API_KEY")
    if not base:
        print("error: set SUBQ_BASE_URL or pass --base-url (OpenAI-compatible base, e.g. https://.../v1)", file=sys.stderr)
        return 2
    if not key:
        print("error: set SUBQ_API_KEY", file=sys.stderr)
        return 2

    url = base.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    payload: dict[str, object] = {
        "model": args.model or os.environ.get("SUBQ_MODEL", "subq-savant-1.4"),
        "messages": [{"role": "user", "content": prompt_path.read_text(encoding="utf-8")}],
    }
    if args.max_tokens:
        payload["max_tokens"] = args.max_tokens

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=args.timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        print(exc.read().decode("utf-8", "replace"), file=sys.stderr)
        return 2
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"request failed: {exc}", file=sys.stderr)
        return 2

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        print(f"request failed: non-JSON response: {raw[:500]}", file=sys.stderr)
        return 2
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        print(json.dumps(data, indent=2))
        return 2
    if not isinstance(content, str):
        print(json.dumps(data, indent=2))
        return 2
    if args.usage_out:
        Path(args.usage_out).write_text(json.dumps(data.get("usage", {}), indent=2) + "\n", encoding="utf-8")
    print(content)
    return 0


def cmd_prefix(args: argparse.Namespace) -> int:
    a = json.loads(Path(args.receipt).read_text(encoding="utf-8"))
    print(f"prefix:  {a['prefix_sha256'][:16]}  {len(a['files'])} files  ~{fmt_tokens(a['prefix_tokens'])} tokens")
    print(f"mission: {a['mission_sha256'][:16]}  prompt: {a['prompt_sha256'][:16]}  cache-order: {a.get('cache_order')}")
    if not args.compare:
        return 0
    b = json.loads(Path(args.compare).read_text(encoding="utf-8"))
    if a["prefix_sha256"] == b["prefix_sha256"]:
        print("PREFIX MATCH: the two requests share a byte-identical working set")
        return 0
    by_path = {r["path"]: r["sha256"] for r in b["files"]}
    for r in a["files"]:
        if by_path.get(r["path"]) != r["sha256"]:
            print(f"PREFIX DIFFERS: first change at {r['path']}")
            return 1
    print("PREFIX DIFFERS: file sets differ")
    return 1


FORK_ROLES = {
    "falsify": "Try to refute every claim. For each, name the file:line that would falsify it, or say why it survives.",
    "exhaustive": "For every 'only / every / no other / never' claim, search the whole working set for a counterexample and list what you searched.",
    "test-gap": "For each invariant, name the test that would catch its violation, or say that none exists.",
    "assume-wrong": "Assume the answer is wrong. Find the most likely error and the evidence for and against it.",
    "invariant": "Check each numbered invariant against the source and give PASS, FAIL or UNVERIFIED with path:line.",
}


def cmd_fork(args: argparse.Namespace) -> int:
    """N verifier prompts that share one byte-identical prefix."""
    src = Path(args.pack)
    if not src.is_file():
        print(f"error: no such file: {src}", file=sys.stderr)
        return 2
    text = src.read_text(encoding="utf-8", errors="replace")
    marker = "## Output contract"
    i = text.find(marker)
    if i < 0:
        print(f"error: no '{marker}' section in {src}", file=sys.stderr)
        return 2
    prefix, contract = text[:i], text[i:]
    names = list(FORK_ROLES)[: max(1, args.roles)]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for n, role in enumerate(names, 1):
        body = prefix + f"## Your role in this fork: {role}\n\n{FORK_ROLES[role]}\n\n" + contract
        (out / f"fork-{n:02d}-{role}.md").write_text(body, encoding="utf-8")
    receipt = {
        "schema": "resident-fork-v1",
        "prefix_sha256": hashlib.sha256(prefix.encode()).hexdigest(),
        "prefix_tokens": estimate_tokens(prefix),
        "roles": names,
        "forks": [f"fork-{n:02d}-{r}.md" for n, r in enumerate(names, 1)],
    }
    (out / "FORK.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(names)} forks sharing a {fmt_tokens(receipt['prefix_tokens'])}-token prefix -> {out}")
    print(f"  prefix sha256 {receipt['prefix_sha256'][:16]}")
    return 0


def cmd_drift(args: argparse.Namespace) -> int:
    """Compare a pack receipt with the live tree: what changed since the request."""
    receipt = json.loads(Path(args.receipt).read_text(encoding="utf-8"))
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    before = {r["path"]: r["sha256"] for r in receipt.get("files", [])}
    after = {}
    files, _ = collect_files(root)
    for f in files:
        after[f.path] = hashlib.sha256((root / f.path).read_bytes()).hexdigest()
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    modified = sorted(p for p in set(before) & set(after) if before[p] != after[p])
    print(f"drift: {len(modified)} modified, {len(removed)} removed, {len(added)} added")
    for label, items in (("modified", modified), ("removed", removed), ("added", added)):
        for p in items[:20]:
            print(f"  {label}: {p}")
    if not (added or removed or modified):
        print("  none -- the tree matches the receipt")
        return 0
    return 1


INV_RE = re.compile(r"^\s*-\s*(INV-\d+)\s*:\s*(.+)$", re.MULTILINE)
VERDICT_RE = re.compile(r"^\s*(INV-\d+)\s*:\s*(PASS|FAIL|UNVERIFIED)\b(.*)$", re.MULTILINE)


def parse_invariants(text: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2).strip()) for m in INV_RE.finditer(text)]


def cmd_fork_plan(args: argparse.Namespace) -> int:
    """Partition a checkpoint's invariants into independent verifier briefs."""
    path = Path(args.checkpoint)
    if not path.is_file():
        print(f"error: no such file: {path}", file=sys.stderr)
        return 2
    invs = parse_invariants(path.read_text(encoding="utf-8", errors="replace"))
    if not invs:
        print("error: no INV-n rows in the checkpoint", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    buckets: list[list[tuple[str, str]]] = [[] for _ in range(args.forks)]
    for i, row in enumerate(invs):
        buckets[i % args.forks].append(row)
    for n, rows in enumerate(buckets, 1):
        assigned = "\n".join(f"- {k}: {v}" for k, v in rows) or "- (none)"
        (out / f"verifier-{n:02d}.md").write_text(
            f"""# Verifier fork {n} of {args.forks}

You verify. You do not fix, edit, or decide scope.

## Assigned invariants

{assigned}

## Rules

- Read the source and the diff yourself; never trust a surgeon's summary.
- Never edit files. Never read another fork's verdict.
- Write `VERDICT-{n:02d}.md` with exactly one line per assigned invariant:
  `INV-1: PASS|FAIL|UNVERIFIED -- path:line and what you checked`
- A verdict without `path:line` evidence is UNVERIFIED, not PASS.
""",
            encoding="utf-8",
        )
    print(f"wrote {args.forks} verifier briefs for {len(invs)} invariants -> {out}")
    return 0


def cmd_fork_merge(args: argparse.Namespace) -> int:
    """Merge verifier verdicts into one matrix, flagging conflicts and gaps."""
    d = Path(args.dir)
    if not d.is_dir():
        print(f"error: not a directory: {d}", file=sys.stderr)
        return 2
    files = sorted(d.glob("VERDICT-*.md"))
    if not files:
        print(f"error: no VERDICT-*.md in {d}", file=sys.stderr)
        return 2
    table: dict[str, dict[str, str]] = {}
    for f in files:
        for m in VERDICT_RE.finditer(f.read_text(encoding="utf-8", errors="replace")):
            table.setdefault(m.group(1), {})[f.stem] = m.group(2)
    rows = ["# Verdict matrix", "", "| INV | " + " | ".join(f.stem for f in files) + " | status |",
            "| --- |" + " --- |" * len(files) + " --- |"]
    conflicts = missing = 0
    for inv in sorted(table, key=lambda x: int(x.split("-")[1])):
        votes = table[inv]
        vals = set(votes.values())
        status = "CONFLICT" if len(vals) > 1 else ("MISSING" if len(votes) < len(files) else "AGREED")
        conflicts += status == "CONFLICT"
        missing += status == "MISSING"
        cells = [votes.get(f.stem, "-") for f in files]
        rows.append(f"| {inv} | " + " | ".join(cells) + f" | {status} |")
    rows += ["", f"{len(table)} invariants, {conflicts} conflicts, {missing} with missing verdicts"]
    text = "\n".join(rows)
    (d / "VERDICTS.md").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 1 if conflicts else 0


def render_key_skeleton(task: str, facts: int, source: str = "") -> str:
    """A key file with N inert slots: fill them from the repo, then seal."""
    quoted = "\n".join(f"> {ln}" if ln.strip() else ">" for ln in task.rstrip().splitlines())
    slots = "\n".join(f"<!-- {i} --> - FACT: <claim> | <path>" for i in range(1, facts + 1))
    where = f"Task source: `{source}`\n\n" if source and source != task else ""
    return f"""# Answer key

{where}Write every fact from the target repository alone, before the run, and never send
this file to the model. One fact per line: `- FACT: <claim> | <required path>`.

`<claim>` is what the answer must say; `<required path>` is the file it must cite.
Replace each slot below (`<!-- n --> - FACT: ...`) with a real fact line. A slot left
as a comment is ignored by the scorer. Delete the slots you cannot ground.

## Task

{quoted}

## Facts (0 of {facts} written)

{slots}
"""


def cmd_key(args: argparse.Namespace) -> int:
    """Commit-reveal for answer keys: generate, seal the hash before the run, verify it after."""
    if args.action == "gen":
        task = getattr(args, "task", None)
        if not task:
            print("error: key gen needs --task FILE (or the task text)", file=sys.stderr)
            return 2
        tp = Path(task)
        task_text = tp.read_text(encoding="utf-8") if tp.is_file() else task
        if not task_text.strip():
            print("error: the task is empty", file=sys.stderr)
            return 2
        facts = getattr(args, "facts", None)
        facts = 10 if facts is None else facts
        if facts < 1:
            print("error: --facts must be at least 1", file=sys.stderr)
            return 2
        out = args.out or args.key
        if not out:
            print("error: key gen needs an output: --out KEY (or the key positional)", file=sys.stderr)
            return 2
        dest = Path(out)
        dest.parent.mkdir(parents=True, exist_ok=True)
        src = str(tp) if tp.is_file() else ""
        dest.write_text(render_key_skeleton(task_text, facts, src), encoding="utf-8")
        print(f"wrote {dest}: {facts} fact slots")
        print(f"  fill the slots from the repo, then: resident key seal {dest}")
        return 0
    if not args.key:
        print("error: key file is required for seal/verify", file=sys.stderr)
        return 2
    path = Path(args.key)
    if not path.is_file():
        print(f"error: no such file: {path}", file=sys.stderr)
        return 2
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    facts = sum(1 for ln in data.decode("utf-8", "replace").splitlines()
                if re.match(r"\s*(?:[-*]\s*)?FACT:", ln, re.IGNORECASE))
    if args.action == "seal":
        seal = {
            "schema": "resident-key-seal-v1",
            "key_sha256": digest,
            "key_bytes": len(data),
            "key_facts": facts,
            "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "note": "Commit this file before the run; reveal the key only after every arm is scored.",
        }
        out = Path(args.out or (str(path) + ".seal.json"))
        out.write_text(json.dumps(seal, indent=2) + "\n", encoding="utf-8")
        print(f"sealed {path}: {digest}")
        print(f"  {facts} facts, {len(data)} bytes -> {out}")
        print("  commit the seal before the run; do not commit the key yet")
        return 0
    if not args.seal:
        print("error: key verify needs --seal FILE", file=sys.stderr)
        return 2
    seal_path = Path(args.seal)
    if not seal_path.is_file():
        print(f"error: no such file: {seal_path}", file=sys.stderr)
        return 2
    try:
        seal = json.loads(seal_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"error: {seal_path} is not a seal JSON file: {exc}", file=sys.stderr)
        return 2
    if seal.get("key_sha256") == digest:
        print(f"SEAL OK: {path} matches {args.seal} ({facts} facts)")
        return 0
    print(f"SEAL MISMATCH: {path} is {digest}, sealed {seal.get('key_sha256')}", file=sys.stderr)
    return 1


def cmd_seam(args: argparse.Namespace) -> int:
    """CLI entry for the seam test: what a split cannot see."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import seam_test

    argv = ["--answer", args.answer, "--root", args.root, "--parts", args.parts, "--unit", args.unit]
    if args.json:
        argv.append("--json")
    return seam_test.main(argv)


# --------------------------------------------------------------------------- report


def build_report(root: Path, task: str = "", answer: str = "", window: int = WINDOW_DEFAULT) -> dict:
    """A judge-facing report card, built only from what can be checked."""
    files, skipped = collect_files(root)
    total = sum(f.tokens for f in files)
    report: dict = {
        "root": str(root.resolve()),
        "files": len(files),
        "skipped": [{"path": p, "why": w} for p, w in skipped],
        "tokens_estimate": total,
        "windows": {
            str(w): {"pct": round(zone_for(total, w).pct, 1), "zone": zone_for(total, w).name}
            for w in (1_000_000, 2_000_000, 4_000_000)
        },
    }
    if task:
        for budget in (200_000, 1_000_000):
            _, included, _ = build_pack(root, files, task, window, max_total_tokens=budget)
            seen = sum(f.tokens for f in included)
            report[f"budget_{budget}"] = {
                "files": len(included),
                "tokens": seen,
                "coverage": round(seen / total * 100, 1) if total else 0.0,
            }
    if answer:
        text = Path(answer).read_text(encoding="utf-8", errors="replace")
        rows = check_citations(root, text)
        report["citations"] = {"total": len(rows), "bad": sum(1 for r in rows if r["status"] != "ok")}
    return report


def render_report(rep: dict) -> str:
    out = [
        f"# Resident report: `{rep['root']}`",
        "",
        f"- Text files: {rep['files']} ({len(rep['skipped'])} skipped)",
        f"- Size: ~{fmt_tokens(rep['tokens_estimate'])} tokens (estimate)",
        "",
        "## What fits",
        "",
        "| Window | Occupancy | Zone |",
        "| --- | --- | --- |",
    ]
    for w, z in rep["windows"].items():
        out.append(f"| {fmt_tokens(int(w))} | {z['pct']}% | {z['zone']} |")
    budgets = sorted(k for k in rep if k.startswith("budget_"))
    if budgets:
        out += ["", "## What a budget can see", "",
                "| Budget | Files | ~Tokens | Coverage |", "| --- | --- | --- | --- |"]
        for k in budgets:
            b = rep[k]
            out.append(f"| {fmt_tokens(int(k.split('_')[1]))} | {b['files']} | {fmt_tokens(b['tokens'])} | {b['coverage']}% |")
    if "citations" in rep:
        c = rep["citations"]
        out += ["", "## Citations in the answer", "", f"- checked: {c['total']}", f"- bad: {c['bad']}"]
    out += [
        "",
        "## What this did not check",
        "",
        "- Whether the answer is correct -- only whether its citations resolve.",
        "- A retrieval baseline: the budget rows are dependency-order truncation, not an optimized agent.",
        "- Token counts are `chars/4` estimates, never a billing number.",
        "- This is not a score. It is an inventory.",
    ]
    return "\n".join(out)


def render_report_html(rep: dict) -> str:
    """The same report card as one static, self-contained page."""
    rows = "".join(f"<tr><td>{w}</td><td>{z['pct']}%</td><td>{z['zone']}</td></tr>"
                   for w, z in rep["windows"].items())
    budgets = "".join(
        f"<tr><td>{k.split('_')[1]}</td><td>{rep[k]['files']}</td><td>{rep[k]['tokens']:,}</td><td>{rep[k]['coverage']}%</td></tr>"
        for k in sorted(k for k in rep if k.startswith("budget_"))
    )
    cites = ""
    if "citations" in rep:
        c = rep["citations"]
        cites = f"<h2>Citations</h2><p>checked {c['total']}, bad {c['bad']}</p>"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Resident report</title>
<style>body{{font:16px/1.5 ui-monospace,monospace;max-width:52rem;margin:3rem auto;padding:0 1rem;background:#0b0c0d;color:#ece9df}}
table{{border-collapse:collapse;margin:1rem 0}}td,th{{border:1px solid #3a3a38;padding:.3rem .7rem;text-align:left}}
h1,h2{{font-weight:600}}code{{color:#ffe237}}</style></head><body>
<h1>Resident report</h1>
<p><code>{rep['root']}</code></p>
<p>{rep['files']} text files · ~{rep['tokens_estimate']:,} tokens (estimate)</p>
<h2>What fits</h2><table><tr><th>Window</th><th>Occupancy</th><th>Zone</th></tr>{rows}</table>
<h2>What a budget can see</h2><table><tr><th>Budget</th><th>Files</th><th>Tokens</th><th>Coverage</th></tr>{budgets}</table>
{cites}
<h2>What this did not check</h2>
<ul><li>Whether the answer is correct -- only whether its citations resolve.</li>
<li>A retrieval baseline: the budget rows are dependency-order truncation.</li>
<li>Token counts are estimates, never a billing number.</li>
<li>This is not a score. It is an inventory.</li></ul>
</body></html>"""


def cmd_dose(args: argparse.Namespace) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import dose

    argv = [args.root, "--budgets", args.budgets, "--window", str(args.window), "--out", args.out]
    if args.task:
        argv += ["--task", args.task]
    if args.key:
        argv += ["--key", args.key]
    if args.seal:
        argv += ["--seal", args.seal]
    if args.dry_run:
        argv.append("--dry-run")
    if args.json:
        argv.append("--json")
    return dose.main(argv)


def cmd_report(args: argparse.Namespace) -> int:
    root = Path(args.root)
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    task = ""
    if args.task:
        tp = Path(args.task)
        task = tp.read_text(encoding="utf-8") if tp.is_file() else args.task
    rep = build_report(root, task, args.answer, args.window)
    if args.html:
        page = render_report_html(rep)
        if args.out:
            Path(args.out).write_text(page, encoding="utf-8")
            print(f"wrote {args.out}")
        else:
            print(page)
    elif args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(render_report(rep))
    return 0


# --------------------------------------------------------------------------- init

HARNESS_PATHS = {
    "opencode": (".opencode/skills/resident", ".opencode/commands"),
    "claude": (".claude/skills/resident", ".claude/commands"),
    "codex": (".codex/skills/resident", None),
}


def cmd_init(args: argparse.Namespace) -> int:
    src = Path(__file__).resolve().parent.parent
    target = Path(args.target).resolve()
    if not (src / "SKILL.md").is_file() or not (src / "references").is_dir():
        print(
            "error: init needs the Resident repository next to the CLI (SKILL.md and references/ "
            "were not found). Run it from a clone, or install the skill from the repo.",
            file=sys.stderr,
        )
        return 2
    skill_rel, cmd_rel = HARNESS_PATHS[args.harness]
    skill_dir = target / skill_rel
    if skill_dir.exists() and not args.force:
        print(f"error: {skill_dir} exists; pass --force to overwrite", file=sys.stderr)
        return 2
    copied = 0
    for item in ("SKILL.md", "references", "assets", "scripts"):
        s = src / item
        if not s.exists():
            continue
        if s.is_dir():
            for f in sorted(s.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    out = skill_dir / item / f.relative_to(s)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, out)
                    copied += 1
        else:
            skill_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, skill_dir / item)
            copied += 1
    if cmd_rel:
        dest = target / cmd_rel
        dest.mkdir(parents=True, exist_ok=True)
        names = []
        for f in sorted((src / "integrations/opencode/commands").glob("*.md")):
            shutil.copy2(f, dest / f.name)
            names.append("/" + f.stem)
            copied += 1
    print(f"installed {copied} files for {args.harness} into {target}")
    print(f"  skill:    {skill_dir}")
    if cmd_rel:
        print(f"  commands: {target / cmd_rel}  ({', '.join(names)})")
    return 0


# --------------------------------------------------------------------------- verify sarif


def to_sarif(rows: list[dict]) -> dict:
    """Bad citation rows as SARIF 2.1.0, so a PR check can consume them."""
    results = []
    for r in rows:
        start = r["start"] if r["start"] is not None else 1
        results.append({
            "ruleId": "resident/citation",
            "level": "error",
            "message": {"text": f"{r['status']}: {r['path']}:{start}"},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": r["path"]},
                    "region": {"startLine": start},
                }
            }],
        })
    return {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [{
            "tool": {"driver": {
                "name": "resident",
                "version": VERSION,
                "rules": [{"id": "resident/citation", "shortDescription": {"text": "path:line citation does not resolve"}}],
            }},
            "results": results,
        }],
    }


# --------------------------------------------------------------------------- cli


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="resident", description="Whole-repo context tooling for long-context agents.")
    p.add_argument("--version", action="version", version=f"resident {VERSION}")
    sub = p.add_subparsers(dest="command", required=True)

    m = sub.add_parser("manifest", help="inventory a repo and plan a load order")
    m.add_argument("root")
    m.add_argument("--window", type=int, default=WINDOW_DEFAULT)
    m.add_argument("--json", action="store_true")
    m.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    m.set_defaults(func=cmd_manifest)

    pk = sub.add_parser("pack", help="build one request containing the whole working set")
    pk.add_argument("root")
    pk.add_argument("--task", default="", help="the mission for this request")
    pk.add_argument("--out", help="write the prompt here instead of stdout")
    pk.add_argument("--window", type=int, default=WINDOW_DEFAULT)
    pk.add_argument("--max-file-tokens", type=int, default=0, help="drop files above this size (0 = keep all)")
    pk.add_argument("--max-total-tokens", type=int, default=0, help="stop loading after this budget (0 = no cap)")
    pk.add_argument("--include-secrets", action="store_true", help="pack .env/keys/credentials too (off by default)")
    pk.add_argument("--focus", default="", help="a path or topic to cross-check against the whole working set")
    pk.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    pk.add_argument("--include-from", metavar="FILE", help="only pack files listed in FILE (one repo-relative path per line) -- an oracle-retrieval arm")
    pk.add_argument("--force", action="store_true", help="write even if over the window")
    pk.add_argument("--cache-order", action="store_true", help="stable working set first, mission last, for prefix reuse")
    pk.add_argument("--receipt", help="write a prefix receipt (per-file hashes, prefix hash, mission hash) here")
    pk.add_argument("--line-numbers", action="store_true", help="prefix every source line with its line number (NNNN|text) so citations can be exact")
    pk.set_defaults(func=cmd_pack)

    mp = sub.add_parser("map", help="write a REPO_MAP.md skeleton from the manifest")
    mp.add_argument("root")
    mp.add_argument("--out")
    mp.add_argument("--window", type=int, default=WINDOW_DEFAULT)
    mp.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    mp.set_defaults(func=cmd_map)

    sp = sub.add_parser("split", help="partition a repo into balanced verifier slices")
    sp.add_argument("root")
    sp.add_argument("--parts", type=int, default=3)
    sp.add_argument("--out-dir")
    sp.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    sp.set_defaults(func=cmd_split)

    z = sub.add_parser("zone", help="occupancy, zone and policy")
    z.add_argument("--tokens", type=int, required=True)
    z.add_argument("--window", type=int, default=WINDOW_DEFAULT)
    z.set_defaults(func=cmd_zone)

    c = sub.add_parser("check", help="validate a checkpoint before resuming")
    c.add_argument("file")
    c.add_argument("--window", type=int, default=None, help="override the window in the occupancy line")
    c.set_defaults(func=cmd_check)

    v = sub.add_parser("verify", help="check every path:line citation in an answer or report")
    v.add_argument("file")
    v.add_argument("--root", default=".", help="repository the citations are relative to")
    v.add_argument("--json", action="store_true")
    v.add_argument("--sarif", action="store_true", help="emit SARIF 2.1.0 for CI/PR annotations")
    v.add_argument("--github", action="store_true", help="emit GitHub Actions error annotations")
    v.add_argument("--quotes", action="store_true", help="also verify backticked quotes near their citation")
    v.add_argument("--strict-quotes", action="store_true", help="fail on quote mismatches too (heuristic)")
    v.add_argument("--load-bearing", action="store_true", help="check that each quote is unique to the file it cites")
    v.add_argument("--strict-load-bearing", action="store_true", help="fail when a quote is not unique")
    v.add_argument("--prompt", help="the packed request the answer came from: check that cited files were resident")
    v.add_argument("--strict-prompt", action="store_true", help="fail when a citation is inadmissible")
    v.add_argument("--atoms", action="store_true", help="check that backticked atoms appear in the file they cite")
    v.add_argument("--strict-atoms", action="store_true", help="fail when an atom is not in the cited file")
    v.set_defaults(func=cmd_verify)

    r = sub.add_parser("run", help="run an explicit command and log exit, time and failure tail")
    r.add_argument("--cmd", required=True, help="command to run (executed with the shell)")
    r.add_argument("--root", default=".", help="working directory")
    r.add_argument("--tail", type=int, default=2048, help="bytes of output to keep")
    r.add_argument("--out", help="ledger directory for cmd.txt, tail.txt and result.json")
    r.set_defaults(func=cmd_run)

    call = sub.add_parser("call", help="send a packed prompt to an OpenAI-compatible SubQ endpoint")
    call.add_argument("--prompt", required=True)
    call.add_argument("--model", default=None)
    call.add_argument("--base-url", default=None)
    call.add_argument("--max-tokens", type=int, default=0)
    call.add_argument("--timeout", type=int, default=600)
    call.add_argument("--dry-run", action="store_true", help="print the model, prompt size, zone and list cost; no key needed")
    call.add_argument("--usage-out", help="write the provider usage JSON here")
    call.set_defaults(func=cmd_call)

    fk = sub.add_parser("fork", help="N verifier prompts sharing one byte-identical prefix")
    fk.add_argument("pack", help="a packed request (Markdown)")
    fk.add_argument("--roles", type=int, default=3)
    fk.add_argument("--out", required=True)
    fk.set_defaults(func=cmd_fork)

    dr = sub.add_parser("drift", help="what changed since a pack receipt was written")
    dr.add_argument("--receipt", required=True)
    dr.add_argument("--root", required=True)
    dr.set_defaults(func=cmd_drift)

    fp = sub.add_parser("fork-plan", help="split a checkpoint's invariants into independent verifier briefs")
    fp.add_argument("--checkpoint", required=True)
    fp.add_argument("--forks", type=int, default=3)
    fp.add_argument("--out", required=True)
    fp.set_defaults(func=cmd_fork_plan)

    fm = sub.add_parser("fork-merge", help="merge verifier verdicts, flagging conflicts and gaps")
    fm.add_argument("--dir", required=True)
    fm.set_defaults(func=cmd_fork_merge)

    k = sub.add_parser("key", help="generate, seal an answer key before a run, verify it after")
    k.add_argument("action", choices=["gen", "seal", "verify"])
    k.add_argument("key", nargs="?", help="the answer key file (gen: output if --out is omitted)")
    k.add_argument("--seal", help="the seal file to verify against")
    k.add_argument("--out", help="where to write the seal (default: <key>.seal.json) or the generated key")
    k.add_argument("--task", help="gen: task file (or the task text) to build the skeleton from")
    k.add_argument("--facts", type=int, default=10, help="gen: number of fact slots (default: 10)")
    k.set_defaults(func=cmd_key)

    sm = sub.add_parser("seam", help="what a split cannot see: per-claim analysis of an answer")
    sm.add_argument("--answer", required=True)
    sm.add_argument("--root", required=True)
    sm.add_argument("--parts", default="2,4,8")
    sm.add_argument("--unit", choices=["paragraph", "line"], default="paragraph")
    sm.add_argument("--json", action="store_true")
    sm.set_defaults(func=cmd_seam)

    ds = sub.add_parser("dose", help="how much context one task needs, at several budgets")
    ds.add_argument("root")
    ds.add_argument("--task", default="")
    ds.add_argument("--key", help="sealed key: enables recall and the knee")
    ds.add_argument("--seal", help="seal for --key: refuse to score if the key changed after sealing")
    ds.add_argument("--budgets", default="100k,200k,400k,700k,whole")
    ds.add_argument("--window", type=int, default=WINDOW_DEFAULT)
    ds.add_argument("--dry-run", action="store_true")
    ds.add_argument("--out", default="dose-out")
    ds.add_argument("--json", action="store_true")
    ds.set_defaults(func=cmd_dose)

    rep = sub.add_parser("report", help="a report card for any repository (judge mode)")
    rep.add_argument("root")
    rep.add_argument("--task", help="also show what a 200k and 1M budget can see for this task (a file or the text)")
    rep.add_argument("--answer", help="also check the answer's path:line citations")
    rep.add_argument("--window", type=int, default=WINDOW_DEFAULT)
    rep.add_argument("--json", action="store_true")
    rep.add_argument("--html", action="store_true", help="emit one static HTML page instead of Markdown")
    rep.add_argument("--out", help="write the HTML page here")
    rep.set_defaults(func=cmd_report)

    pre = sub.add_parser("prefix", help="summarize a pack receipt, or compare two prefixes")
    pre.add_argument("--receipt", required=True)
    pre.add_argument("--compare", help="another receipt: prove the working set is byte-identical")
    pre.set_defaults(func=cmd_prefix)

    init = sub.add_parser("init", help="install the skill (and OpenCode commands) into a project")
    init.add_argument("target", nargs="?", default=".", help="project directory (default: .)")
    init.add_argument("--harness", choices=sorted(HARNESS_PATHS), default="opencode")
    init.add_argument("--force", action="store_true", help="overwrite an existing install")
    init.set_defaults(func=cmd_init)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
