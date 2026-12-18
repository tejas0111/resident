#!/usr/bin/env python3
"""Seam test: how much of a whole-repo answer is unseeable from any proper slice?

Every claim in an answer cites evidence files. If a claim needs two files and the
repo is cut into N parts, the claim is invisible unless one part holds both. A
negative or exhaustive claim ("only caller", "every 429 path") quantifies over the
artifact, so it is unprovable from any proper slice by construction -- retrieval is
just the extreme of this family.

    python3 scripts/seam_test.py --answer ANSWER.md --root /path/to/repo --parts 2,4,8
    python3 scripts/seam_test.py --answer ANSWER.md --root /path/to/repo --parts 4 \
        --html examples/seam-fhevm.html --title "Seam analysis: fhevm at 4 parts"

--html writes one self-contained page (no external assets) for the first part count
in --parts, using the balanced split: a summary strip, then one row per claim.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import resident  # noqa: E402

EXHAUSTIVE = re.compile(
    r"\b(only|every|all|no other|none|never|unique|exactly|always|nowhere|0 mismatches)\b",
    re.IGNORECASE,
)


def units(answer: str, unit: str = "paragraph") -> list[str]:
    """Claim-bearing units: paragraphs (default) or single lines."""
    if unit == "line":
        return [ln for ln in answer.splitlines() if ln.strip()]
    blocks, cur = [], []
    for ln in answer.splitlines():
        if ln.strip():
            cur.append(ln)
        elif cur:
            blocks.append("\n".join(cur))
            cur = []
    if cur:
        blocks.append("\n".join(cur))
    return blocks


def _flat(text: str) -> str:
    return " ".join(text.split())


def _clip(text: str, limit: int) -> str:
    """Flatten to one line and cut at a word boundary, with an ellipsis."""
    text = _flat(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0] or text[:limit]
    return cut + " …"


def classify(text: str, root: Path) -> dict | None:
    """Evidence files for one unit, plus its visibility class."""
    files: list[str] = []
    for m in resident.CITE_RE.finditer(text):
        rel = m.group(1).lstrip("./")
        if rel not in files and (root / rel).is_file():
            files.append(rel)
    if not files:
        return None
    exhaustive = bool(EXHAUSTIVE.search(text)) and "inference" not in text.lower()
    kind = "exhaustive" if exhaustive else ("cross" if len(files) > 1 else "single")
    return {"kind": kind, "files": files, "text": _flat(text), "excerpt": _clip(text, 110)}


def balanced_parts(root: Path, n: int) -> list[set[str]]:
    files, _ = resident.collect_files(root)
    bins, _ = resident.split_files(files, n)
    return [{f.path for f in b} for b in bins]


def directory_parts(root: Path, n: int) -> list[set[str]]:
    """Greedy directory grouping by token weight: keeps a module in one part."""
    files, _ = resident.collect_files(root)
    groups: dict[str, int] = {}
    members: dict[str, list[str]] = {}
    for f in files:
        top = f.path.split("/", 1)[0] if "/" in f.path else "."
        groups[top] = groups.get(top, 0) + f.tokens
        members.setdefault(top, []).append(f.path)
    order = sorted(groups, key=groups.get, reverse=True)
    parts: list[set[str]] = [set() for _ in range(n)]
    loads = [0] * n
    for d in order:
        i = loads.index(min(loads))
        parts[i].update(members[d])
        loads[i] += groups[d]
    return parts


def dependency_parts(root: Path, n: int) -> list[set[str]]:
    """Balanced prefixes of the suggested load order (manifests first, tests last)."""
    files, _ = resident.collect_files(root)
    ordered = resident.suggest_load_order(files)
    total = sum(f.tokens for f in ordered) or 1
    parts: list[set[str]] = [set() for _ in range(n)]
    running = 0
    for f in ordered:
        i = min(n - 1, running * n // total)
        parts[i].add(f.path)
        running += f.tokens
    return parts


STRATEGIES = {"balanced": balanced_parts, "directory": directory_parts, "dependency": dependency_parts}


def evaluate(claims: list[dict], parts: list[set[str]]) -> dict:
    visible = [c for c in claims if any(set(c["files"]) <= p for p in parts)]
    cross = [c for c in claims if c["kind"] == "cross"]
    straddled = [c for c in cross if not any(set(c["files"]) <= p for p in parts)]
    exh = [c for c in claims if c["kind"] == "exhaustive"]
    # "only / every / no other" quantifies over the whole artifact: no proper slice
    # can prove it, even if the cited files happen to sit in one part.
    exh_unprovable = exh if len(parts) > 1 else []
    return {
        "parts": len(parts),
        "claims": len(claims),
        "visible": len(visible),
        "straddled_cross": len(straddled),
        "exhaustive": len(exh),
        "exhaustive_unprovable": len(exh_unprovable),
        "examples": [c["excerpt"] for c in straddled[:5]],
        "part_tokens": None,
    }


# --------------------------------------------------------------------------- HTML

HTML_STYLE = """
:root {
  --bg: #08111f;
  --panel: #0c1a2b;
  --panel-2: #0f2136;
  --ink: #d9e4ec;
  --muted: #7f93a7;
  --line: #1c3148;
  --good: #7ee0b8;
  --accent: #39c0d6;
  --bad: #e8735a;
  --mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace;
}
* { box-sizing: border-box; }
html { background: var(--bg); color-scheme: dark; }
body {
  margin: 0; background: var(--bg); color: var(--ink);
  font: 15px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  -webkit-font-smoothing: antialiased;
}
main { max-width: 1160px; margin: 0 auto; padding: 44px 26px 60px; }
.eyebrow {
  margin: 0 0 8px; font: 11px/1.2 var(--mono); letter-spacing: .18em;
  text-transform: uppercase; color: var(--accent);
}
h1 { margin: 0 0 10px; font-size: clamp(22px, 3vw, 32px); line-height: 1.2; font-weight: 600; letter-spacing: -.01em; }
.meta { margin: 0; font: 12px/1.5 var(--mono); color: var(--muted); overflow-wrap: anywhere; }
.summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(132px, 1fr)); gap: 10px; margin: 28px 0 18px; }
.stat {
  display: flex; flex-direction: column; gap: 2px; padding: 12px 14px;
  background: var(--panel); border: 1px solid var(--line); border-radius: 10px;
}
.num { font: 600 26px/1.1 var(--mono); color: var(--ink); font-variant-numeric: tabular-nums; }
.num.good { color: var(--good); }
.num.accent { color: var(--accent); }
.num.bad { color: var(--bad); }
.label { font-size: 12px; color: var(--muted); letter-spacing: .02em; }
.sub { font: 10px/1.2 var(--mono); color: var(--muted); opacity: .8; }
.lede { max-width: 72ch; margin: 16px 0 26px; color: var(--muted); font-size: 14px; }
.lede strong { color: var(--ink); font-weight: 600; }
.table-wrap { background: var(--panel); border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
thead th {
  padding: 10px 12px; text-align: left; white-space: nowrap; border-bottom: 1px solid var(--line);
  background: var(--panel-2); color: var(--muted);
  font: 10px/1.2 var(--mono); letter-spacing: .12em; text-transform: uppercase;
}
tbody td { padding: 12px; border-top: 1px solid var(--line); vertical-align: top; }
tbody tr:first-child td { border-top: 0; }
tbody tr.straddled { box-shadow: inset 3px 0 0 var(--bad); }
tbody tr.unprovable { box-shadow: inset 3px 0 0 rgba(232, 115, 90, .55); }
tbody tr.visible { box-shadow: inset 3px 0 0 rgba(126, 224, 184, .35); }
.claim-text { max-width: 72ch; margin: 0; color: var(--ink); }
.kind, .flag {
  display: inline-block; padding: 2px 7px; border: 1px solid currentColor; border-radius: 999px;
  font: 600 10px/1.5 var(--mono); letter-spacing: .08em; text-transform: uppercase; white-space: nowrap;
}
.kind-single { color: var(--good); }
.kind-cross { color: var(--accent); }
.kind-exhaustive { color: var(--bad); }
.flag.good { color: var(--good); }
.flag.bad { color: var(--bad); }
.note { display: block; margin-top: 4px; font: 10px/1.4 var(--mono); color: var(--muted); }
.files-meta { margin-bottom: 5px; font: 10px/1.4 var(--mono); color: var(--muted); }
.filegroup { display: flex; gap: 6px; align-items: baseline; margin-top: 3px; }
.part { flex: none; min-width: 30px; font: 600 10px/1.6 var(--mono); color: var(--accent); }
code { font: 11px/1.5 var(--mono); color: #b8c9d8; overflow-wrap: anywhere; }
footer {
  max-width: 90ch; margin-top: 26px; padding-top: 16px; border-top: 1px solid var(--line);
  font: 11px/1.6 var(--mono); color: var(--muted);
}
@media (max-width: 760px) {
  main { padding: 30px 14px 44px; }
  thead { display: none; }
  table, tbody, tr, td { display: block; width: 100%; }
  tbody tr { padding: 10px 0; border-top: 1px solid var(--line); }
  tbody td { border: 0; padding: 4px 12px; }
}
"""


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _stat(metric: str, value: int, label: str, tone: str = "", sub: str = "") -> str:
    classes = f"num {tone}".strip()
    sub_html = f'<span class="sub">{_esc(sub)}</span>' if sub else ""
    return (
        f'<div class="stat"><span class="{classes}" data-metric="{metric}" data-count="{value}">'
        f"{value}</span><span class=\"label\">{_esc(label)}</span>{sub_html}</div>"
    )


def render_html(payload: dict, claims: list[dict], parts: list[set[str]], title: str = "") -> str:
    """One self-contained page for a single split: summary strip, then per-claim rows."""
    n = len(parts)
    classes = payload["classes"]
    row = evaluate(claims, parts)
    where = {f: i for i, p in enumerate(parts) for f in p}
    answer_name = Path(payload["answer"]).name
    root_name = Path(payload["root"]).name
    heading = title.strip() or f"Seam analysis: {answer_name} in {root_name}"

    rows: list[str] = []
    for c in claims:
        groups: dict[int | None, list[str]] = {}
        for f in c["files"]:
            groups.setdefault(where.get(f), []).append(f)
        order = sorted(groups, key=lambda i: (i is None, i if i is not None else 0))
        hits = [i for i, p in enumerate(parts) if set(c["files"]) <= p]
        spans = [i for i in order if i is not None]

        file_bits = []
        for i in order:
            label = f"P{i + 1}" if i is not None else "?"
            chips = " ".join(f"<code>{_esc(f)}</code>" for f in sorted(groups[i]))
            file_bits.append(f'<span class="filegroup"><span class="part">{label}</span>{chips}</span>')
        meta = f'{len(c["files"])} file{"s" if len(c["files"]) != 1 else ""}'
        if len(spans) > 1:
            meta += " · spans " + " ".join(f"P{i + 1}" for i in spans)
        files_cell = f'<div class="files-meta">{meta}</div>' + "".join(file_bits)

        if c["kind"] == "exhaustive":
            detail = "exhaustive" + (f" · files in P{hits[0] + 1}" if hits else "")
            contain = f'<span class="flag bad">no</span><span class="note">{detail}</span>'
            verdict = ('<span class="flag bad">unprovable</span>'
                       '<span class="note">quantifies over the whole artifact</span>')
            row_class = "unprovable"
        elif hits:
            contain = f'<span class="flag good">yes</span><span class="note">P{hits[0] + 1}</span>'
            verdict = (f'<span class="flag good">visible</span>'
                       f'<span class="note">all evidence in P{hits[0] + 1}</span>')
            row_class = "visible"
        else:
            contain = '<span class="flag bad">no</span>'
            verdict = ('<span class="flag bad">straddled</span>'
                       '<span class="note">no part holds all evidence</span>')
            row_class = "straddled"

        rows.append(
            f'<tr class="claim {row_class}"><td><p class="claim-text">{_esc(_clip(c["text"], 220))}</p></td>'
            f'<td><span class="kind kind-{c["kind"]}">{c["kind"]}</span></td>'
            f'<td class="files">{files_cell}</td><td>{contain}</td><td>{verdict}</td></tr>'
        )

    summary = "".join(
        [
            _stat("claims", len(claims), "claims"),
            _stat("single", classes["single"], "single-file", "good"),
            _stat("cross", classes["cross"], "cross-file", "accent"),
            _stat("exhaustive", classes["exhaustive"], "exhaustive"),
            _stat("straddled", row["straddled_cross"], "cross straddled", "bad",
                  f"of {classes['cross']} cross"),
            _stat("unprovable", row["exhaustive_unprovable"], "unprovable", "bad",
                  f"of {classes['exhaustive']} exhaustive"),
        ]
    )
    lede = (
        f"At <strong>{n} balanced parts</strong>, {row['visible']} of {len(claims)} claims have all "
        "their evidence in one part. Every cross-file claim whose evidence is split across parts is "
        "straddled; every exhaustive claim is unprovable from any proper slice, even when its cited "
        "files happen to share a part."
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(heading)}</title>
<style>{HTML_STYLE}</style>
</head>
<body>
<main>
<header>
<p class="eyebrow">seam analysis</p>
<h1>{_esc(heading)}</h1>
<p class="meta">{_esc(answer_name)} · {_esc(root_name)} · {n} parts · balanced split · {_esc(payload["unit"])} units</p>
</header>
<section class="summary" aria-label="summary">{summary}</section>
<p class="lede">{lede}</p>
<div class="table-wrap">
<table>
<caption class="sub" style="text-align:left;padding:8px 12px 0">Per-claim visibility at {n} balanced parts</caption>
<thead><tr><th scope="col">Claim</th><th scope="col">Kind</th><th scope="col">Files (part)</th><th scope="col">In one part?</th><th scope="col">Verdict</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody>
</table>
</div>
<footer>Generated by <code>scripts/seam_test.py</code> from <code>{_esc(answer_name)}</code> against <code>{_esc(root_name)}</code>.
This is a mechanism analysis of one recorded answer, not a proof about all answers and not a benchmark.
The claim inventory is extracted post hoc from the answer's own citations, and "exhaustive" is a wording heuristic.</footer>
</main>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="seam_test", description=__doc__.splitlines()[0])
    p.add_argument("--answer", required=True)
    p.add_argument("--root", required=True)
    p.add_argument("--parts", default="2,4,8", help="comma-separated part counts")
    p.add_argument("--unit", choices=["paragraph", "line"], default="paragraph")
    p.add_argument("--json", action="store_true")
    p.add_argument("--out", help="write JSON here")
    p.add_argument("--html", metavar="OUT", help="write a self-contained HTML analysis here")
    p.add_argument("--title", default="", help="title for the HTML page")
    args = p.parse_args(argv)

    root = Path(args.root).resolve()
    answer_path = Path(args.answer)
    if not root.is_dir() or not answer_path.is_file():
        print("error: missing answer file or repo root", file=sys.stderr)
        return 2
    answer = answer_path.read_text(encoding="utf-8", errors="replace")
    claims = [c for c in (classify(u, root) for u in units(answer, args.unit)) if c]
    counts = {k: sum(1 for c in claims if c["kind"] == k) for k in ("single", "cross", "exhaustive")}

    part_counts = [int(x) for x in args.parts.split(",") if x.strip()]
    results = []
    for n in part_counts:
        for name, builder in STRATEGIES.items():
            if n > len({f for c in claims for f in c["files"]}):
                continue
            row = evaluate(claims, builder(root, n))
            row["strategy"] = name
            results.append(row)

    payload = {"answer": str(answer_path), "root": str(root), "unit": args.unit,
               "claims": len(claims), "classes": counts, "results": results}
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    html_out = None
    if args.html:
        first = part_counts[0] if part_counts else 0
        chosen = next((r for r in results if r["parts"] == first and r["strategy"] == "balanced"), None)
        if chosen is None and results:
            chosen = results[0]
        if chosen is None:
            print("warning: no split results, HTML not written", file=sys.stderr)
        else:
            page = render_html(payload, claims, balanced_parts(root, chosen["parts"]), args.title)
            html_out = Path(args.html)
            html_out.parent.mkdir(parents=True, exist_ok=True)
            html_out.write_text(page, encoding="utf-8")

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"seam test: {len(claims)} claims from {answer_path.name} "
          f"(single {counts['single']}, cross {counts['cross']}, exhaustive {counts['exhaustive']})")
    print(f"{'parts':>5}  {'strategy':<10}  {'visible':>7}  {'straddled':>9}  {'exh-uns provable':>14}")
    for r in results:
        print(f"{r['parts']:>5}  {r['strategy']:<10}  {r['visible']:>3}/{r['claims']:<3}  "
              f"{r['straddled_cross']:>9}  {r['exhaustive_unprovable']:>6}/{r['exhaustive']:<6}")
    examples = next((r["examples"] for r in results if r["parts"] == 4 and r["strategy"] == "balanced"), [])
    if examples:
        print("\nstraddled at 4-way balanced (examples):")
        for e in examples:
            print(f"  - {e}")
    if html_out is not None:
        print(f"\nhtml: {html_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
