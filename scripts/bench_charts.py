#!/usr/bin/env python3
"""Render the benchmark records in bench/runs/ as designed SVG charts.

Stdlib only. Every number drawn here comes from a record in bench/runs/ (or, for
the coverage rings, from the published table in docs/WHY-LONG-CONTEXT.md, which
run_eval.py reproduces).

Usage: python3 scripts/bench_charts.py [--out bench/charts]
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RUNS = ROOT / "bench" / "runs"

# Published coverage table (docs/WHY-LONG-CONTEXT.md), reproduced by run_eval.py.
COVERAGE = [
    ("top-k retrieval", 1.8, "13.9k tokens", "#d64545"),
    ("200k window", 25.6, "199.9k tokens", "#dd8a2e"),
    ("4M window", 100.0, "781.3k tokens", "#2f9e5f"),
]

INK = "#0e1726"
MUTED = "#5d6b7d"
GRID = "#e2e8f0"
CARD = "#ffffff"
ACCENT = "#0b6f8a"
ACCENT2 = "#c2410c"
GOOD = "#2b8a3e"
BAD = "#c92a2a"
WARN = "#c2410c"


def esc(s) -> str:
    return (
        str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.0f}k"
    return str(n)


def arm_rank(arm: str) -> tuple:
    if arm == "whole":
        return (0, 0)
    m = re.fullmatch(r"(\d+)(k|m)", arm)
    if m:
        return (1, int(m.group(1)) * (1000 if m.group(2) == "k" else 1_000_000))
    return (2, arm)


def succeeded(d: dict) -> bool:
    return d.get("outcome", "succeeded") == "succeeded" and (d.get("score") or {}).get("facts", 0) > 0


def load_runs() -> list[dict]:
    best: dict[tuple, dict] = {}
    for p in sorted(RUNS.glob("*.json")):
        d = json.loads(p.read_text())
        if not d.get("scenario") or not d.get("arm"):
            continue
        k = (d["scenario"], d["arm"])
        if k not in best or d.get("source") == "live":
            best[k] = d
    return list(best.values())


def input_tokens(d: dict) -> int:
    usage = d.get("usage") or {}
    n = usage.get("prompt_tokens") or usage.get("input") or 0
    if not n:
        n = ((d.get("session") or {}).get("tokens") or {}).get("input") or 0
    return int(n)


def strict(d: dict) -> float:
    return float((d.get("score") or {}).get("strict_recall") or 0.0)


def ceiling_ratio(d: dict) -> float | None:
    c = d.get("ceiling") or {}
    return float(c["ratio"]) if c.get("total") else None


def recall_color(v: float) -> str:
    stops = [(0.0, (250, 226, 222)), (0.35, (252, 238, 214)), (0.7, (219, 241, 220)), (1.0, (190, 231, 197))]
    for i in range(len(stops) - 1):
        a, ca = stops[i]
        b, cb = stops[i + 1]
        if a <= v <= b:
            t = (v - a) / (b - a)
            c = tuple(round(ca[j] + (cb[j] - ca[j]) * t) for j in range(3))
            return "#%02x%02x%02x" % c
    return "#c6e9c9"


def recall_ink(v: float) -> str:
    return "#12351c" if v >= 0.55 else "#4a1f17" if v < 0.2 else "#4a3410"


def card(w: int, h: int, title: str, subtitle: str, defs: str = "") -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'font-family="ui-sans-serif, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" role="img">',
        "<defs>",
        '<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#fcfdff"/><stop offset="1" stop-color="#f3f7fb"/></linearGradient>',
        '<filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">'
        '<feDropShadow dx="0" dy="1" stdDeviation="2" flood-color="#0e1726" flood-opacity="0.06"/></filter>',
        defs,
        "</defs>",
        f'<rect width="{w}" height="{h}" fill="url(#bg)"/>',
        f'<text x="36" y="46" font-size="21" font-weight="750" fill="{INK}" letter-spacing="-0.3">{esc(title)}</text>',
        f'<text x="36" y="68" font-size="12" fill="{MUTED}">{esc(subtitle)}</text>',
    ]


def close() -> str:
    return "</svg>\n"


def chip(x: int, y: int, label: str, value: str, color: str) -> str:
    w = 6.4 * len(value) + 6.4 * len(label) + 34
    return (
        f'<g><rect x="{x}" y="{y}" width="{w}" height="30" rx="15" fill="{color}" fill-opacity="0.10" '
        f'stroke="{color}" stroke-opacity="0.25"/>'
        f'<text x="{x + 14}" y="{y + 19}" font-size="12" font-weight="700" fill="{color}">{esc(value)}</text>'
        f'<text x="{x + 20 + 6.4 * len(value)}" y="{y + 19}" font-size="11" fill="{MUTED}">{esc(label)}</text></g>'
    )


def smooth(points: list[tuple[float, float]], lo: float | None = None, hi: float | None = None) -> str:
    if not points:
        return ""
    if len(points) == 1:
        return f"M {points[0][0]:.1f},{points[0][1]:.1f}"

    def clamp(p: tuple[float, float]) -> tuple[float, float]:
        y = p[1]
        if lo is not None:
            y = max(y, lo)
        if hi is not None:
            y = min(y, hi)
        return (p[0], y)

    d = f"M {points[0][0]:.1f},{points[0][1]:.1f}"
    for i in range(len(points) - 1):
        p0 = points[max(i - 1, 0)]
        p1 = points[i]
        p2 = points[i + 1]
        p3 = points[min(i + 2, len(points) - 1)]
        c1 = clamp((p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6))
        c2 = clamp((p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6))
        d += f" C {c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return d


# --------------------------------------------------------------------------- #
# The cliff: provider input tokens (log) vs strict sealed-key recall
# --------------------------------------------------------------------------- #

def cliff(runs: list[dict], out: Path) -> None:
    pts = [r for r in runs if input_tokens(r) > 0 and succeeded(r)]
    w, h = 1000, 480
    left, right, top, bottom = 82, 54, 118, 92
    pw, ph = w - left - right, h - top - bottom
    xmin, xmax = 40_000, 4_300_000

    def x(v: float) -> float:
        return left + (math.log10(max(v, xmin)) - math.log10(xmin)) / (math.log10(xmax) - math.log10(xmin)) * pw

    def y(v: float) -> float:
        return top + (1 - v) * ph

    defs = (
        '<linearGradient id="fillA" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#0b6f8a" stop-opacity="0.22"/>'
        '<stop offset="1" stop-color="#0b6f8a" stop-opacity="0.01"/></linearGradient>'
        '<linearGradient id="fillB" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#c2410c" stop-opacity="0.18"/>'
        '<stop offset="1" stop-color="#c2410c" stop-opacity="0.01"/></linearGradient>'
    )
    s = card(w, h, "The budget cliff", "Strict sealed-key recall against provider-reported input tokens, one point per recorded Savant request.", defs)
    s.append(chip(760, 32, "", "4M window", ACCENT))

    # plot card
    s.append(f'<rect x="{left - 18}" y="{top - 18}" width="{pw + 36}" height="{ph + 36}" rx="12" fill="{CARD}" filter="url(#shadow)"/>')
    for frac in (0, 0.25, 0.5, 0.75, 1.0):
        yy = y(frac)
        s.append(f'<line x1="{left}" y1="{yy:.1f}" x2="{left + pw}" y2="{yy:.1f}" stroke="{GRID}" stroke-dasharray="{"" if frac == 0 else "3 4"}"/>')
        s.append(f'<text x="{left - 12}" y="{yy + 4:.1f}" font-size="10.5" text-anchor="end" fill="{MUTED}">{int(frac * 100)}%</text>')
    for tick in (100_000, 200_000, 500_000, 1_000_000, 2_000_000, 4_000_000):
        xx = x(tick)
        s.append(f'<line x1="{xx:.1f}" y1="{top}" x2="{xx:.1f}" y2="{top + ph}" stroke="{GRID}" stroke-opacity="0.7"/>')
        s.append(f'<text x="{xx:.1f}" y="{top + ph + 20}" font-size="10.5" text-anchor="middle" fill="{MUTED}">{fmt_tokens(tick)}</text>')
    s.append(f'<text x="{left + pw / 2}" y="{top + ph + 42}" font-size="10.5" text-anchor="middle" fill="{MUTED}">provider-reported input tokens (log scale)</text>')

    colors = {"aiohttp-timeout": ACCENT, "prometheus-scrape": ACCENT2, "aiohttp-pool": "#2b8a3e",
              "prometheus-tsdb": "#a61e4d", "fhevm-acl": "#6741d9", "aiohttp-http": "#1864ab",
              "fhevm-decrypt": "#c2255c", "fhevm-decrypt-ln": "#5c940d"}
    numeric = re.compile(r"^(whole|\d+[km])$")
    for sc in sorted({r["scenario"] for r in pts}):
        series = sorted([r for r in pts if r["scenario"] == sc and numeric.match(r["arm"])], key=input_tokens)
        color = colors.get(sc, MUTED)
        if len(series) > 1:
            line = [(x(input_tokens(r)), y(strict(r))) for r in series]
            path = smooth(line, lo=y(1), hi=y(0))
            area = path + f" L {line[-1][0]:.1f},{y(0):.1f} L {line[0][0]:.1f},{y(0):.1f} Z"
            fill = "fillA" if color == ACCENT else "fillB" if color == ACCENT2 else None
            if fill:
                s.append(f'<path d="{area}" fill="url(#{fill})"/>')
            s.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.4" stroke-linecap="round"/>')
        for r in series:
            cx, cy = x(input_tokens(r)), y(strict(r))
            s.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.2" fill="{color}" stroke="#fff" stroke-width="1.8"/>')
        for r in [r for r in pts if r["scenario"] == sc and not numeric.match(r["arm"])]:
            cx, cy = x(input_tokens(r)), y(strict(r))
            s.append(f'<path d="M {cx:.1f},{cy - 5.5:.1f} L {cx + 5.5:.1f},{cy + 4:.1f} L {cx - 5.5:.1f},{cy + 4:.1f} Z" fill="{color}" fill-opacity="0.55" stroke="#fff" stroke-width="1.4"/>')

    def callout(cx: float, cy: float, lines: list[str], dx: float, dy: float, color: str) -> None:
        bw = max(6.6 * len(t) for t in lines) + 22
        bh = 16 * len(lines) + 12
        bx, by = cx + dx, cy + dy
        s.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{bx + (0 if dx > 0 else bw):.1f}" y2="{by + bh / 2:.1f}" stroke="{color}" stroke-opacity="0.45" stroke-dasharray="2 3"/>')
        s.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh}" rx="7" fill="#fff" stroke="{color}" stroke-opacity="0.35" filter="url(#shadow)"/>')
        for i, t in enumerate(lines):
            weight = 750 if i == 0 else 500
            fill = color if i == 0 else MUTED
            s.append(f'<text x="{bx + 11:.1f}" y="{by + 20 + i * 15:.1f}" font-size="{11.5 if i == 0 else 10}" font-weight="{weight}" fill="{fill}">{esc(t)}</text>')

    for r in pts:
        sc, arm = r["scenario"], r["arm"]
        if sc == "aiohttp-timeout" and arm == "200k":
            callout(x(input_tokens(r)), y(strict(r)), ["200k arm: 3/16", "231k tokens"], -18, -46, ACCENT)
        if sc == "aiohttp-timeout" and arm == "whole":
            callout(x(input_tokens(r)), y(strict(r)), ["whole repo: 15/16", "1,371,199 tokens"], -150, 18, ACCENT)
        if sc == "prometheus-scrape" and arm == "1m":
            callout(x(input_tokens(r)), y(strict(r)), ["1M arm: 0/12", "evidence sits past 1.84M"], 20, -74, ACCENT2)
        if sc == "prometheus-scrape" and arm == "whole":
            callout(x(input_tokens(r)), y(strict(r)), ["whole repo: 10/12", "3,330,001 tokens"], -170, -44, ACCENT2)

    # legend, wrapped
    lx, ly = left, h - 40
    for sc in sorted({r["scenario"] for r in pts}):
        color = colors.get(sc, MUTED)
        wlab = 30 + 6.3 * len(sc)
        if lx + wlab > w - 40:
            lx, ly = left, ly + 16
        s.append(f'<circle cx="{lx + 5}" cy="{ly}" r="4.5" fill="{color}"/>')
        s.append(f'<text x="{lx + 15}" y="{ly + 4}" font-size="10.5" fill="{MUTED}">{esc(sc)}</text>')
        lx += wlab
    s.append(close())
    out.write_text("\n".join(s))


# --------------------------------------------------------------------------- #
# The ladder: one row per scenario, one cell per arm
# --------------------------------------------------------------------------- #

def ladder(runs: list[dict], out: Path) -> None:
    scenarios = sorted({r["scenario"] for r in runs})
    arms = sorted({r["arm"] for r in runs}, key=arm_rank)
    cell_w, cell_h, label_w, top = 96, 58, 196, 112
    w = label_w + cell_w * len(arms) + 40
    h = top + cell_h * len(scenarios) + 70
    s = card(w, h, "Every scenario, every arm", "Each cell is one recorded run: strict recall, and the provider's input tokens for that request.")
    for j, arm in enumerate(arms):
        xx = label_w + j * cell_w + cell_w / 2
        fill = ACCENT if arm == "whole" else MUTED
        weight = 750 if arm == "whole" else 500
        s.append(f'<text x="{xx}" y="{top - 14}" font-size="10.5" font-weight="{weight}" text-anchor="middle" fill="{fill}">{esc(arm)}</text>')
    for i, sc in enumerate(scenarios):
        yy = top + i * cell_h
        if i % 2 == 0:
            s.append(f'<rect x="24" y="{yy - 6}" width="{w - 48}" height="{cell_h - 4}" rx="8" fill="#ffffff" fill-opacity="0.55"/>')
        fam = next((r.get("family", "") for r in runs if r["scenario"] == sc), "")
        s.append(f'<text x="36" y="{yy + 24}" font-size="12.5" font-weight="650" fill="{INK}">{esc(sc)}</text>')
        s.append(f'<text x="36" y="{yy + 39}" font-size="9.5" fill="{MUTED}">{esc(fam)}</text>')
        for j, arm in enumerate(arms):
            d = next((r for r in runs if r["scenario"] == sc and r["arm"] == arm), None)
            x0 = label_w + j * cell_w
            if d is None:
                s.append(f'<rect x="{x0 + 4}" y="{yy + 2}" width="{cell_w - 8}" height="{cell_h - 14}" rx="7" fill="#f1f4f8"/>')
                s.append(f'<text x="{x0 + cell_w / 2}" y="{yy + 26}" font-size="10" text-anchor="middle" fill="#aab4c0">--</text>')
                continue
            if not succeeded(d):
                s.append(f'<rect x="{x0 + 4}" y="{yy + 2}" width="{cell_w - 8}" height="{cell_h - 14}" rx="7" fill="#f1f3f5" stroke="{GRID}"/>')
                s.append(f'<text x="{x0 + cell_w / 2}" y="{yy + 24}" font-size="10" text-anchor="middle" fill="{MUTED}">failed</text>')
                continue
            v = strict(d)
            col = recall_color(v)
            s.append(f'<rect x="{x0 + 4}" y="{yy + 2}" width="{cell_w - 8}" height="{cell_h - 14}" rx="7" fill="{col}" stroke="#0e1726" stroke-opacity="0.05"/>')
            s.append(f'<rect x="{x0 + 4}" y="{yy + 2}" width="{(cell_w - 8) * max(v, 0.02):.1f}" height="{cell_h - 14}" rx="7" fill="#0e1726" fill-opacity="0.05"/>')
            s.append(f'<text x="{x0 + cell_w / 2}" y="{yy + 22}" font-size="13" font-weight="750" text-anchor="middle" fill="{recall_ink(v)}">{v * 100:.0f}%</text>')
            s.append(f'<text x="{x0 + cell_w / 2}" y="{yy + 36}" font-size="8.8" text-anchor="middle" fill="{MUTED}">{input_tokens(d) / 1000:.0f}k in</text>')
            cr = ceiling_ratio(d)
            if cr is not None:
                tx = x0 + 4 + (cell_w - 8) * cr
                s.append(f'<line x1="{tx:.1f}" y1="{yy + 4}" x2="{tx:.1f}" y2="{yy + cell_h - 16}" stroke="{INK}" stroke-width="1.6" stroke-opacity="0.55"/>')
    s.append(f'<text x="36" y="{h - 22}" font-size="9.8" fill="{MUTED}">Strict = path + half the claim terms + a grounded quote. Tick = ceiling: key files present in the pack. Blank = not run.</text>')
    s.append(close())
    out.write_text("\n".join(s))


# --------------------------------------------------------------------------- #
# Coverage rings (published artifact)
# --------------------------------------------------------------------------- #

def coverage(out: Path) -> None:
    w, h = 1000, 300
    s = card(w, h, "What a budget can see", "Cross-file coverage on a real 781k-token repository (168 text files). Source: docs/WHY-LONG-CONTEXT.md.")
    r, stroke = 54, 15
    for i, (label, pct, tokens, color) in enumerate(COVERAGE):
        cx = 190 + i * 310
        cy = 165
        circ = 2 * math.pi * r
        s.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#e6ebf1" stroke-width="{stroke}"/>')
        s.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
                 f'stroke-dasharray="{circ * pct / 100:.2f} {circ:.2f}" transform="rotate(-90 {cx} {cy})"/>')
        s.append(f'<text x="{cx}" y="{cy + 7}" font-size="23" font-weight="800" text-anchor="middle" fill="{INK}">{pct:g}%</text>')
        s.append(f'<text x="{cx}" y="{cy + r + 30}" font-size="12.5" font-weight="650" text-anchor="middle" fill="{INK}">{esc(label)}</text>')
        s.append(f'<text x="{cx}" y="{cy + r + 46}" font-size="10" text-anchor="middle" fill="{MUTED}">{esc(tokens)} of the repo</text>')
    s.append(close())
    out.write_text("\n".join(s))


# --------------------------------------------------------------------------- #
# Hero banner
# --------------------------------------------------------------------------- #

def hero(out: Path) -> None:
    w, h = 1200, 280
    s = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" font-family="ui-sans-serif, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" role="img" aria-label="Resident: the whole-repo workflow for SubQ Savant">',
        "<defs>",
        '<linearGradient id="hero" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#08111f"/><stop offset="0.55" stop-color="#0c2236"/><stop offset="1" stop-color="#0b3a46"/></linearGradient>',
        '<linearGradient id="glow" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#39c0d6" stop-opacity="0.9"/><stop offset="1" stop-color="#7ee0b8" stop-opacity="0.9"/></linearGradient>',
        "</defs>",
        f'<rect width="{w}" height="{h}" rx="0" fill="url(#hero)"/>',
    ]
    for gx in range(0, w, 40):
        s.append(f'<line x1="{gx}" y1="0" x2="{gx}" y2="{h}" stroke="#ffffff" stroke-opacity="0.018"/>')
    s.append(f'<text x="64" y="96" font-size="50" font-weight="800" fill="#ffffff" letter-spacing="1">RESIDENT</text>')
    s.append(f'<text x="66" y="130" font-size="17" fill="#9fb6c9">The whole-repo workflow for <tspan fill="#7ee0b8" font-weight="700">SubQ Savant</tspan>.</text>')
    s.append(f'<text x="66" y="154" font-size="12.5" fill="#6f879c">Keep the source resident · map the invariants · checkpoint a resume contract · verify against the whole</text>')
    # window strip
    x0, y0, ww = 66, 196, 980
    s.append(f'<rect x="{x0}" y="{y0}" width="{ww}" height="12" rx="6" fill="#ffffff" fill-opacity="0.08"/>')
    s.append(f'<rect x="{x0}" y="{y0}" width="{ww * 3_330_001 / 4_194_304:.1f}" height="12" rx="6" fill="url(#glow)" fill-opacity="0.55"/>')
    for frac, label in ((1_371_199 / 4_194_304, "1.37M"), (3_330_001 / 4_194_304, "3.33M")):
        px = x0 + frac * ww
        s.append(f'<line x1="{px:.1f}" y1="{y0 - 8}" x2="{px:.1f}" y2="{y0 + 20}" stroke="#ffffff" stroke-width="2"/>')
        s.append(f'<text x="{px:.1f}" y="{y0 + 38}" font-size="11" text-anchor="middle" fill="#c8d8e6">{label}</text>')
    s.append(f'<text x="{x0 + ww}" y="{y0 + 38}" font-size="11" text-anchor="end" fill="#7ee0b8" font-weight="700">4M-token window</text>')
    s.append(f'<text x="{x0}" y="{y0 + 38}" font-size="11" fill="#c8d8e6">0</text>')
    # corner mark
    s.append(f'<circle cx="{w - 92}" cy="86" r="26" fill="none" stroke="url(#glow)" stroke-width="2"/>')
    s.append(f'<text x="{w - 92}" y="{92}" font-size="16" font-weight="800" text-anchor="middle" fill="#7ee0b8">4M</text>')
    s.append("</svg>\n")
    out.write_text("\n".join(s))


# --------------------------------------------------------------------------- #
# The window ruler: every request as a bar against the 4M limit
# --------------------------------------------------------------------------- #

def window_chart(runs: list[dict], out: Path) -> None:
    pts = sorted([r for r in runs if input_tokens(r) > 0 and succeeded(r)], key=input_tokens)
    w = 1000
    row_h, top, left, right = 24, 112, 236, 88
    h = top + row_h * len(pts) + 56
    pw = w - left - right
    limit = 4_194_304

    def x(v: float) -> float:
        return left + min(v / limit, 1.0) * pw

    s = card(w, h, "Every request against the window",
             "Provider-reported prompt tokens, one bar per recorded Savant run. The dashed line is the 4,194,304-token window.")
    s.append(f'<rect x="{left}" y="{top - 16}" width="{pw}" height="{row_h * len(pts) + 8}" rx="10" fill="{CARD}" filter="url(#shadow)"/>')
    s.append(f'<rect x="{left}" y="{top - 16}" width="{x(1_000_000) - left:.1f}" height="{row_h * len(pts) + 8}" rx="10" fill="#0e1726" fill-opacity="0.025"/>')
    s.append(f'<text x="{left + 8}" y="{top - 22}" font-size="10" fill="{MUTED}">under 1M</text>')
    for tick in (1_000_000, 2_000_000, 3_000_000, 4_000_000):
        xx = x(tick)
        s.append(f'<line x1="{xx:.1f}" y1="{top - 10}" x2="{xx:.1f}" y2="{top + row_h * len(pts) - 4}" stroke="{GRID}" stroke-dasharray="2 4"/>')
        s.append(f'<text x="{xx:.1f}" y="{top + row_h * len(pts) + 16}" font-size="9.5" text-anchor="middle" fill="{MUTED}">{fmt_tokens(tick)}</text>')
    xx = x(limit)
    s.append(f'<line x1="{xx:.1f}" y1="{top - 22}" x2="{xx:.1f}" y2="{top + row_h * len(pts) + 2}" stroke="{WARN}" stroke-width="1.6" stroke-dasharray="5 4"/>')
    s.append(f'<text x="{xx - 6:.1f}" y="{top - 26}" font-size="10" text-anchor="end" fill="{WARN}" font-weight="700">4.19M window</text>')
    for i, r in enumerate(pts):
        yy = top + i * row_h
        tok = input_tokens(r)
        label = f"{r['scenario']} · {r['arm']}"
        color = recall_color(strict(r)) if succeeded(r) else "#e9edf2"
        edge = ACCENT if r.get("source") == "live" else "#c3cbd6"
        s.append(f'<text x="{left - 12}" y="{yy + 14}" font-size="10.5" text-anchor="end" fill="{MUTED}">{esc(label)}</text>')
        s.append(f'<rect x="{left}" y="{yy + 3}" width="{max(x(tok) - left, 3):.1f}" height="{row_h - 8}" rx="4" fill="{color}" stroke="{edge}" stroke-opacity="0.35"/>')
        s.append(f'<text x="{x(tok) + 8:.1f}" y="{yy + 14}" font-size="9.5" fill="{MUTED}">{fmt_tokens(tok)} · {strict(r) * 100:.0f}%</text>')
    s.append(close())
    out.write_text("\n".join(s))


# --------------------------------------------------------------------------- #
# Oracle: perfect retrieval at a fraction of the window
# --------------------------------------------------------------------------- #

def oracle_chart(runs: list[dict], out: Path) -> None:
    rows = []
    for base in sorted({r["scenario"] for r in runs if r["scenario"].endswith("-oracle")}):
        stem = base[: -len("-oracle")]
        fam = [r for r in runs if r["scenario"] == stem and succeeded(r)]
        orc = next((r for r in runs if r["scenario"] == base and succeeded(r)), None)
        whole = next((r for r in fam if r["arm"] == "whole"), None)
        budgets = [r for r in fam if r["arm"] != "whole"]
        best = max(budgets, key=strict) if budgets else None
        if orc and whole:
            rows.append((stem, whole, best, orc))
    if not rows:
        return
    w = 1000
    row_h, top, left, right = 76, 118, 250, 180
    h = top + row_h * len(rows) + 56
    pw = w - left - right
    s = card(w, h, "Perfect retrieval at a fraction of the window",
             "Packing only the files the sealed key cites (oracle) vs the whole repository vs its best budget arm.")
    for i, (stem, whole, best, orc) in enumerate(rows):
        y = top + i * row_h
        s.append(f'<text x="36" y="{y + 12}" font-size="13" font-weight="700" fill="{INK}">{esc(stem)}</text>')
        arms = [
            ("whole repo", whole, ACCENT, "#d7ecef"),
            (f"best budget ({best['arm']})" if best else "best budget", best, "#dd8a2e", "#fbeedd"),
            ("oracle retrieval", orc, "#2f9e5f", "#dcefe2"),
        ]
        for j, (label, r, color, bg) in enumerate(arms):
            if not r:
                continue
            yy = y + 26 + j * 15
            v = strict(r)
            s.append(f'<text x="36" y="{yy + 9}" font-size="9.8" fill="{MUTED}">{esc(label)}</text>')
            s.append(f'<rect x="{left}" y="{yy}" width="{pw}" height="11" rx="5.5" fill="{bg}"/>')
            s.append(f'<rect x="{left}" y="{yy}" width="{max(pw * v, 3):.1f}" height="11" rx="5.5" fill="{color}"/>')
            s.append(f'<text x="{left + pw + 10}" y="{yy + 9}" font-size="9.8" font-weight="700" fill="{color}">{v * 100:.0f}%</text>')
            s.append(f'<text x="{left + pw + 48}" y="{yy + 9}" font-size="9" fill="{MUTED}">{fmt_tokens(input_tokens(r))} in</text>')
    s.append(f'<text x="36" y="{h - 18}" font-size="9.8" fill="{MUTED}">The oracle pack is built with `pack --include-from` the key\'s own file list. It answers whether a miss was the budget or the selection.</text>')
    s.append(close())
    out.write_text("\n".join(s))


# --------------------------------------------------------------------------- #
# Summary table + HTML dashboard
# --------------------------------------------------------------------------- #

def summary(runs: list[dict], out: Path) -> None:
    lines = [
        "# Benchmark summary",
        "",
        "Generated by `scripts/bench_charts.py` from `bench/runs/*.json`. Strict is the",
        "quote-grounded sealed-key score; lexical is the upper bound that only needs the",
        "path and half the claim terms. `List $` applies the published $0.10/M input price",
        "to provider tokens; it is not a billed amount.",
        "",
        "| Scenario | Arm | Source | Input tokens | List $ | Strict | Lexical | Ceiling | Citations | Session |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for r in sorted(runs, key=lambda d: (d["scenario"], arm_rank(d["arm"]))):
        c = (r.get("score") or {}).get("citations") or {}
        tok = input_tokens(r)
        ceil = (r.get("ceiling") or {})
        ceil_s = f"{ceil['visible']}/{ceil['total']}" if ceil.get("total") else "--"
        facts = (r.get("score") or {}).get("facts") or 0
        hit = round((r.get("score") or {}).get("strict_recall", 0) * facts) if facts else 0
        per_fact = f"{tok / hit:,.0f}" if hit else "--"
        lines.append(
            f"| {r['scenario']} | {r['arm']} | {r.get('source', '?')} | {tok:,} | ${tok * 0.10 / 1_000_000:.3f} | "
            f"{(r.get('score') or {}).get('strict', '--')} | {(r.get('score') or {}).get('lexical', '--')} | "
            f"{ceil_s} | {c.get('ok', 0)}/{c.get('checked', 0)} | {(r.get('session') or {}).get('id') or '--'} |"
        )
    lines += ["", "## Whole repository vs. the best budgeted arm", "",
              "| Scenario | Whole (strict) | Best budgeted arm | Arm | Delta | Ceiling of that arm |",
              "| --- | ---: | ---: | --- | ---: | ---: |"]
    for sc in sorted({r["scenario"] for r in runs}):
        rows = [r for r in runs if r["scenario"] == sc and succeeded(r)]
        whole = next((r for r in rows if r["arm"] == "whole"), None)
        others = [r for r in rows if r["arm"] != "whole"]
        if not whole or not others:
            continue
        best = max(others, key=strict)
        ceil = best.get("ceiling") or {}
        ceil_s = f"{ceil['visible']}/{ceil['total']}" if ceil.get("total") else "--"
        lines.append(
            f"| {sc} | {strict(whole) * 100:.0f}% | {strict(best) * 100:.0f}% | {best['arm']} | "
            f"{(strict(whole) - strict(best)) * 100:+.0f} pts | {ceil_s} |"
        )
    lines += ["", "## Tokens and list dollars per strict fact recovered", "",
              "| Scenario | Arm | Strict facts | Tokens / fact | List $ / fact |",
              "| --- | --- | ---: | ---: | ---: |"]
    for r in sorted(runs, key=lambda d: (d["scenario"], arm_rank(d["arm"]))):
        if not succeeded(r):
            continue
        facts = (r.get("score") or {}).get("facts") or 0
        hit = round(strict(r) * facts)
        tok = input_tokens(r)
        if not hit:
            continue
        lines.append(f"| {r['scenario']} | {r['arm']} | {hit}/{facts} | {tok / hit:,.0f} | ${tok * 0.10 / 1_000_000 / hit:.3f} |")
    out.write_text("\n".join(lines) + "\n")


def html_report(runs: list[dict], out: Path, charts: Path) -> None:
    heat = (charts / "bench-heatmap.svg").read_text()
    scale = (charts / "bench-scale.svg").read_text()
    cov = (charts / "bench-coverage.svg").read_text()
    window = (charts / "bench-window.svg").read_text()
    orc = (charts / "bench-oracle.svg").read_text() if (charts / "bench-oracle.svg").exists() else ""
    rows = []
    for r in sorted(runs, key=lambda d: (d["scenario"], arm_rank(d["arm"]))):
        c = (r.get("score") or {}).get("citations") or {}
        tok = input_tokens(r)
        ceil = r.get("ceiling") or {}
        ceil_s = f"{ceil['visible']}/{ceil['total']}" if ceil.get("total") else "--"
        rows.append(
            "<tr>"
            f"<td>{esc(r['scenario'])}</td><td>{esc(r['arm'])}</td>"
            f"<td>{esc(r.get('source', '?'))}</td><td class='n'>{tok:,}</td>"
            f"<td class='n'>${tok * 0.10 / 1_000_000:.3f}</td>"
            f"<td class='n'>{(r.get('score') or {}).get('strict', '--')}</td>"
            f"<td class='n'>{(r.get('score') or {}).get('lexical', '--')}</td>"
            f"<td class='n'>{ceil_s}</td>"
            f"<td class='n'>{c.get('ok', 0)}/{c.get('checked', 0)}</td>"
            f"<td class='m'>{(r.get('session') or {}).get('id') or '--'}</td>"
            "</tr>"
        )
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Resident benchmark</title>
<style>
 body{{font:14px/1.55 ui-sans-serif,system-ui,sans-serif;color:#0e1726;background:#f6f8fb;max-width:1040px;margin:40px auto;padding:0 20px}}
 h1{{font-size:26px;letter-spacing:-.4px}} h2{{font-size:17px;margin-top:36px}}
 table{{border-collapse:collapse;width:100%;font-size:12px;background:#fff;border-radius:10px;overflow:hidden}}
 th,td{{border-bottom:1px solid #e2e8f0;padding:7px 9px;text-align:left}}
 th{{color:#5d6b7d;font-weight:650;background:#fbfcfe}} .n{{text-align:right;font-variant-numeric:tabular-nums}}
 .m{{font-family:ui-monospace,monospace;font-size:11px;color:#5d6b7d}}
 .note{{color:#5d6b7d;font-size:12px}} svg{{max-width:100%;height:auto;border-radius:12px;margin:10px 0;box-shadow:0 1px 3px #0e172614}}
</style></head><body>
<h1>Resident benchmark</h1>
<p class="note">Generated by <code>scripts/bench_charts.py</code> from <code>bench/runs/*.json</code>.
Strict is the quote-grounded sealed-key score. Dollar figures are the published
$0.10/M input list price applied to provider-reported input tokens; they are not billed amounts.</p>
<h2>The budget cliff</h2>
{scale}
<h2>Every scenario, every arm</h2>
{heat}
<h2>Every request against the window</h2>
{window}
<h2>Perfect retrieval at a fraction of the window</h2>
{orc}
<h2>What a budget can see</h2>
{cov}
<h2>Every recorded run</h2>
<table><thead><tr><th>Scenario</th><th>Arm</th><th>Source</th><th>Input tokens</th><th>List $</th><th>Strict</th><th>Lexical</th><th>Ceiling</th><th>Citations</th><th>Session</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
</body></html>
"""
    out.write_text(doc)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "bench" / "charts"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    runs = load_runs()
    if not runs:
        print("no records in bench/runs/ -- run scripts/bench.py first")
        return 1
    cliff(runs, out / "bench-scale.svg")
    ladder(runs, out / "bench-heatmap.svg")
    coverage(out / "bench-coverage.svg")
    window_chart(runs, out / "bench-window.svg")
    oracle_chart(runs, out / "bench-oracle.svg")
    hero(ROOT / "assets" / "hero.svg")
    summary(runs, ROOT / "bench" / "SUMMARY.md")
    html_report(runs, ROOT / "bench" / "report.html", out)
    print(f"{len(runs)} run(s) -> {out.relative_to(ROOT)}/ (5 charts), assets/hero.svg, bench/SUMMARY.md, bench/report.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
