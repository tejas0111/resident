#!/usr/bin/env python3
"""Resident -- 2D motion-graphics segment renderer (Pillow + ffmpeg).

Renders the eleven scenes of the film segment at 1920x1080, 24 fps,
encodes every scene to H.264/yuv420p with ffmpeg, and removes the intermediate
JPEG frames after each scene (the longest scene is 8 s -> 192 frames).

    python3 film2d.py --preview /data/workspace/film2d-preview
    python3 film2d.py --outdir  /data/workspace/film2d

Look: dark editorial. #0B0C0D ground, subtle vignette, light grain, DejaVu Sans
Mono, 120 px margins, left-aligned type, staggered 20 px rise + fade entrances,
animated accent rules.
"""

from __future__ import annotations

import argparse
import math
import random
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

# ------------------------------------------------------------------ format

W, H = 1920, 1080
REPO_URL = "github.com/tejas0111/resident"
FPS = 24
MARGIN = 120
FADE = 0.4                       # seconds, every scene fades in/out
APPEAR = 12 / FPS                # 12-frame entrance
RISE = 20                        # px the entrance slides up

# ------------------------------------------------------------------ brand

CREAM = (0xF4, 0xF1, 0xEC)
GRAY = (0x99, 0x94, 0x89)
YELLOW = (0xFF, 0xE2, 0x37)
ORANGE = (0xEB, 0x52, 0x1E)
GREEN = (0x3F, 0x7D, 0x31)
BLUE = (0x08, 0x52, 0xBC)
BG = (0x0B, 0x0C, 0x0D)

PANEL = (0x12, 0x14, 0x16)
HAIRLINE = (0x2A, 0x2C, 0x2F)
TRACK = (0x1A, 0x1C, 0x1F)
ARROW = (0x3C, 0x3E, 0x42)

FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

# ------------------------------------------------------------------ maths


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else hi if v > hi else v


def smoothstep(v: float) -> float:
    v = clamp(v)
    return v * v * (3 - 2 * v)


def ease_out_cubic(v: float) -> float:
    v = clamp(v)
    return 1 - (1 - v) ** 3


def mix(a, b, p: float):
    p = clamp(p)
    if len(a) == 4 or len(b) == 4:
        a = tuple(a) + ((255,) if len(a) == 3 else ())
        b = tuple(b) + ((255,) if len(b) == 3 else ())
        return tuple(int(a[i] + (b[i] - a[i]) * p) for i in range(4))
    return tuple(int(a[i] + (b[i] - a[i]) * p) for i in range(3))


def rgba(color, alpha: float = 1.0):
    alpha = clamp(alpha)
    return (color[0], color[1], color[2], int(round(255 * alpha)))


def appear(t: float, start: float, dur: float = APPEAR):
    """Entrance progress -> (alpha, rise offset in px)."""
    p = clamp((t - start) / dur) if dur > 0 else 1.0
    e = ease_out_cubic(p)
    return e, RISE * (1 - e)


# ------------------------------------------------------------------ type

_FONTS: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    key = (int(size), bool(bold))
    if key not in _FONTS:
        _FONTS[key] = ImageFont.truetype(FONT_BOLD if bold else FONT_REG, int(size))
    return _FONTS[key]


def fit_font(text: str, max_width: float, start: int, bold: bool = False,
             minimum: int = 16) -> ImageFont.FreeTypeFont:
    size = int(start)
    while size > minimum and font(size, bold).getlength(text) > max_width:
        size -= 2
    return font(size, bold)


def tracked_text(draw: ImageDraw.ImageDraw, xy, text: str,
                 f: ImageFont.FreeTypeFont, fill, tracking: float = 0.0) -> float:
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=f, fill=fill)
        x += f.getlength(ch) + tracking
    return x


def segments(draw: ImageDraw.ImageDraw, xy, parts, f: ImageFont.FreeTypeFont) -> float:
    """Draw [(text, color), ...] left to right; returns the end x."""
    x, y = xy
    for text, color in parts:
        draw.text((x, y), text, font=f, fill=color)
        x += f.getlength(text)
    return x


def accent_rule(draw: ImageDraw.ImageDraw, x: float, y: float, max_width: float,
                t: float, start: float, color, height: int = 4,
                dur: float = 0.5) -> None:
    e, _ = appear(t, start, dur)
    if e <= 0:
        return
    w = max(1, int(max_width * e))
    draw.rectangle((x, y, x + w, y + height - 1), fill=rgba(color, e))


def kicker(draw: ImageDraw.ImageDraw, t: float, text: str, y: int = 150,
           color=YELLOW, start: float = 0.15) -> None:
    e, dy = appear(t, start)
    if e <= 0:
        return
    tracked_text(draw, (MARGIN, y + dy), text, font(28, True), rgba(color, e), tracking=7)


# ------------------------------------------------------------------ ground

_GROUND: Image.Image | None = None
_GRAIN: Image.Image | None = None
_GRAIN_MARGIN = 240
_GRAIN_RNG = random.Random(20261217)


def _build_vignette() -> Image.Image:
    """Radial darkening, built small and upscaled; black where the mask is hot."""
    w, h = W // 8, H // 8
    mask = Image.new("L", (w, h))
    px = mask.load()
    cx, cy = (w - 1) / 2, (h - 1) / 2
    maxd = math.hypot(cx, cy)
    for y in range(h):
        for x in range(w):
            d = math.hypot(x - cx, y - cy) / maxd
            px[x, y] = int(150 * smoothstep((d - 0.28) / 0.72))
    return mask.resize((W, H), Image.BICUBIC)


def _prepare_ground() -> None:
    global _GROUND, _GRAIN
    if _GROUND is not None:
        return
    mask = _build_vignette()
    base = Image.new("RGB", (W, H), BG)
    _GROUND = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), base, mask)
    m = _GRAIN_MARGIN
    noise = Image.effect_noise((W + m, H + m), 16)
    delta = noise.point(lambda v: max(0, min(255, 128 + (v - 128) // 6)))
    _GRAIN = Image.merge("RGB", (delta, delta, delta))


def background() -> Image.Image:
    """Ground colour + vignette + a light frame of grain."""
    _prepare_ground()
    m = _GRAIN_MARGIN
    x = _GRAIN_RNG.randrange(0, m)
    y = _GRAIN_RNG.randrange(0, m)
    grain = _GRAIN.crop((x, y, x + W, y + H))
    return ImageChops.add(_GROUND.copy(), grain, scale=1.0, offset=-128)


# ------------------------------------------------------------------ scenes


def scene_problem(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)
    kicker(d, t, "LONG-CONTEXT AGENTS", y=268)

    accent_rule(d, MARGIN, 318, 220, t, 0.30, YELLOW)

    e, dy = appear(t, 0.35)
    if e > 0:
        f = fit_font("A 4M-token window.", W - 2 * MARGIN, 132, bold=True)
        d.text((MARGIN, 380 + dy), "A 4M-token window.", font=f, fill=rgba(CREAM, e))

    e, dy = appear(t, 0.55)
    if e > 0:
        f = fit_font("Most agents still grep.", W - 2 * MARGIN, 100)
        d.text((MARGIN, 560 + dy), "Most agents still grep.", font=f, fill=rgba(CREAM, e))

    e, dy = appear(t, 0.80)
    if e > 0:
        d.text((MARGIN, 720 + dy), "Retrieval decides what the agent never sees.",
               font=font(40), fill=rgba(GRAY, e))


def scene_built(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)
    kicker(d, t, "WHAT WE BUILT", y=150)

    e, dy = appear(t, 0.25)
    if e > 0:
        d.text((MARGIN, 220 + dy), "Resident", font=font(150, True), fill=rgba(CREAM, e))

    accent_rule(d, MARGIN, 418, 320, t, 0.45, ORANGE)

    e, dy = appear(t, 0.55)
    if e > 0:
        d.text((MARGIN, 466 + dy), "a whole-repo workflow skill for SubQ Savant",
               font=font(42), fill=rgba(GRAY, e))

    items = [
        "one resident prefix",
        "numbered invariants",
        "checkpoints that resume",
        "verifier forks from the map",
    ]
    accents = [YELLOW, ORANGE, GREEN, BLUE]
    for i, item in enumerate(items):
        e, dy = appear(t, 0.95 + i * 0.50)
        if e <= 0:
            continue
        y = 620 + i * 88
        d.rectangle((MARGIN, y + dy + 17, MARGIN + 14, y + dy + 31),
                    fill=rgba(accents[i], e))
        d.text((MARGIN + 50, y + dy), item, font=font(46), fill=rgba(CREAM, e))


def scene_workflow(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)
    kicker(d, t, "THE WORKFLOW", y=150)

    labels = ["MANIFEST", "MAP", "PACK", "CHECKPOINT", "VERIFY"]
    captions = [
        "size the repo",
        "modules + invariants",
        "one request, whole repo",
        "resume contract at 65%",
        "independent verifiers",
    ]
    accents = [YELLOW, ORANGE, GREEN, BLUE, CREAM]

    bw, bh, gap = 280, 140, 70
    y0 = 430
    mid_y = y0 + bh // 2

    # arrows first: they sit in the gaps between the boxes
    for i in range(4):
        p = clamp((t - (0.95 + i * 0.12)) / 0.35)
        if p <= 0:
            continue
        x1 = MARGIN + i * (bw + gap) + bw + 14
        x2 = MARGIN + (i + 1) * (bw + gap) - 14
        xe = x1 + (x2 - x1) * ease_out_cubic(p)
        d.line((x1, mid_y, xe, mid_y), fill=rgba(ARROW, 1), width=2)
        if p > 0.9:
            d.polygon([(x2, mid_y), (x2 - 12, mid_y - 7), (x2 - 12, mid_y + 7)],
                      fill=rgba(ARROW, 1))

    for i, label in enumerate(labels):
        e, dy = appear(t, 0.30 + i * 0.10)
        if e <= 0:
            continue
        x = MARGIN + i * (bw + gap)
        y = y0 + dy
        lit = ease_out_cubic(clamp((t - (1.40 + i * 0.65)) / 0.35))
        acc = accents[i]

        d.rounded_rectangle((x, y, x + bw, y + bh), radius=10,
                            fill=rgba(acc, 0.07 * lit * e),
                            outline=rgba(mix((58, 60, 64), acc, lit), e), width=2)
        d.text((x + 18, y + 14), f"{i + 1:02d}", font=font(16),
               fill=rgba(GRAY, 0.7 * e))

        lf = font(28, True)
        lw = lf.getlength(label)
        d.text((x + (bw - lw) / 2, y + 56), label, font=lf,
               fill=rgba(mix(GRAY, acc, lit), e))

        ce, cdy = appear(t, 1.55 + i * 0.65)
        if ce > 0:
            cf = fit_font(captions[i], bw, 22)
            cw = cf.getlength(captions[i])
            d.text((x + (bw - cw) / 2, y0 + bh + 26 + cdy), captions[i],
                   font=cf, fill=rgba(GRAY, ce))


def scene_request(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)
    kicker(d, t, "ONE REQUEST", y=150)

    e, dy = appear(t, 0.15, 0.5)
    if e > 0:
        top, bottom = 250 + dy, 760 + dy
        d.rounded_rectangle((MARGIN, top, W - MARGIN, bottom), radius=18,
                            fill=rgba(PANEL, e), outline=rgba(HAIRLINE, e), width=2)
        cy = top + 28
        for j, c in enumerate((ORANGE, YELLOW, GREEN)):
            d.ellipse((MARGIN + 28 + j * 24, cy - 6, MARGIN + 40 + j * 24, cy + 6),
                      fill=rgba(c, e))
        d.text((MARGIN + 120, cy - 11), "resident.py", font=font(18), fill=rgba(GRAY, e))
        d.line((MARGIN, top + 54, W - MARGIN, top + 54), fill=rgba(HAIRLINE, e), width=1)

    # typing
    cmd = "$ resident.py pack fhevm-solidity --window 4000000"
    start, cps = 0.60, 0.024
    typed = len(cmd) if t >= start + len(cmd) * cps else (
        max(0, int((t - start) / cps) + 1) if t >= start else 0)
    shown = cmd[:typed]
    tx, ty = MARGIN + 50, 370
    cf = font(34)
    if shown:
        if shown.startswith("$"):
            d.text((tx, ty), "$", font=cf, fill=rgba(GREEN, 1))
            d.text((tx + cf.getlength("$ "), ty), shown[2:], font=cf, fill=rgba(CREAM, 1))
        else:  # pragma: no cover - typing always starts with "$"
            d.text((tx, ty), shown, font=cf, fill=rgba(CREAM, 1))

    done = typed >= len(cmd)
    if not done or int(t * 2) % 2 == 0:
        cx = tx + (cf.getlength(shown) if shown else 0)
        d.rectangle((cx + 3, ty + 5, cx + 19, ty + 35), fill=rgba(YELLOW, 0.9))

    # command output
    e, dy = appear(t, 2.05, 0.4)
    if e > 0:
        f = font(30)
        segments(d, (tx, 470 + dy),
                 [("168 files \u00b7 ", rgba(GRAY, e)), ("781k tokens", rgba(CREAM, e))], f)

    e, dy = appear(t, 2.55, 0.4)
    if e > 0:
        f = font(30)
        segments(d, (tx, 535 + dy),
                 [("coverage at 4M window: ", rgba(GRAY, e)), ("100%", rgba(YELLOW, e))], f)

    # muted caption
    e, dy = appear(t, 3.15)
    if e > 0:
        d.text((MARGIN, 832 + dy), "no chunker. no vector db.", font=font(38),
               fill=rgba(GRAY, e))


def scene_measure(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)
    kicker(d, t, "THE MEASUREMENT", y=150)

    e, dy = appear(t, 0.25)
    if e > 0:
        f = fit_font("Coverage on a real 781k-token repo", W - 2 * MARGIN, 88, bold=True)
        d.text((MARGIN, 210 + dy), "Coverage on a real 781k-token repo",
               font=f, fill=rgba(CREAM, e))

    rows = [
        ("top-k retrieval", 0.018, "1.8%", GRAY),
        ("200k window", 0.256, "25.6%", GRAY),
        ("SubQ 4M window", 1.000, "100%", CREAM),
    ]
    maxw = W - 2 * MARGIN
    for i, (name, frac, value, col) in enumerate(rows):
        e, dy = appear(t, 0.50 + i * 0.25)
        if e <= 0:
            continue
        y = 430 + i * 150
        d.text((MARGIN, y + dy), name, font=font(32),
               fill=rgba(GRAY if i < 2 else CREAM, e))
        vf = font(32, True)
        d.text((W - MARGIN - vf.getlength(value), y + dy), value,
               font=vf, fill=rgba(col, e))

        d.rounded_rectangle((MARGIN, y + 48 + dy, W - MARGIN, y + 82 + dy),
                            radius=17, fill=rgba(TRACK, e))
        g = ease_out_cubic(clamp((t - (0.70 + i * 0.25)) / 0.7))
        if g > 0:
            fw = max(6, int(maxw * frac * g))
            d.rounded_rectangle((MARGIN, y + 48 + dy, MARGIN + fw, y + 82 + dy),
                                radius=17, fill=rgba(col, e))

    e, dy = appear(t, 1.50, 0.6)
    if e > 0:
        note = "Raising top-k to 400 reaches 65% -- with a 507k-token payload."
        f = fit_font(note, W - 2 * MARGIN, 30)
        d.text((MARGIN, 910 + dy), note, font=f, fill=rgba(GRAY, e))


def scene_result(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)
    kicker(d, t, "THE RESULT", y=150)

    e, dy = appear(t, 0.25)
    if e > 0:
        f = fit_font("Two sealed-key calibration runs", W - 2 * MARGIN, 88, bold=True)
        d.text((MARGIN, 210 + dy), "Two sealed-key calibration runs",
               font=f, fill=rgba(CREAM, e))

    accent_rule(d, MARGIN, 335, 260, t, 0.45, GREEN)

    rows = [
        [("fixture-01", GRAY), ("  resident ", CREAM), ("6/6", CREAM),
         ("  vs  ", GRAY), ("rag-iter ", GRAY), ("4/6", GRAY)],
        [("fixture-02", GRAY), ("  resident ", CREAM), ("9/9", CREAM),
         ("  vs  ", GRAY), ("rag-iter ", GRAY), ("7/9", GRAY)],
    ]
    for i, parts in enumerate(rows):
        e, dy = appear(t, 0.70 + i * 0.30)
        if e <= 0:
            continue
        y = 455 + i * 95
        f = font(40)
        colored = [(text, rgba(color, e)) for text, color in parts]
        end = segments(d, (MARGIN, y + dy), colored, f)
        d.line((MARGIN, y + dy + 58, min(end, W - MARGIN), y + dy + 58),
               fill=rgba(HAIRLINE, e), width=1)

    e, dy = appear(t, 1.45, 0.5)
    if e > 0:
        f = font(36)
        segments(d, (MARGIN, 690 + dy), [
            ("pre-registered FHEVM run: ", rgba(GRAY, e)),
            ("13/14", rgba(YELLOW, e)),
            (" lexical, ", rgba(GRAY, e)),
            ("13/14", rgba(YELLOW, e)),
            (" strict", rgba(GRAY, e)),
        ], f)

    e, dy = appear(t, 2.05, 0.6)
    if e > 0:
        note = "n=1, one scorer -- a signal, not proof"
        f = fit_font(note, W - 2 * MARGIN, 30)
        d.text((MARGIN, 900 + dy), note, font=f, fill=rgba(GRAY, e))


def scene_subq(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)
    kicker(d, t, "BUILT FOR SUBQ", y=150)

    for i, line in enumerate(("Runs in OpenCode", "on Savant's 4M window")):
        e, dy = appear(t, 0.25 + i * 0.15)
        if e <= 0:
            continue
        f = fit_font(line, W - 2 * MARGIN, 104, bold=True)
        d.text((MARGIN, 230 + i * 140 + dy), line, font=f, fill=rgba(CREAM, e))

    chips = [("/resident-map", YELLOW),
             ("/resident-checkpoint", ORANGE),
             ("/resident-verify", GREEN)]
    x = MARGIN
    for i, (text, col) in enumerate(chips):
        e, dy = appear(t, 0.95 + i * 0.18)
        f = font(30)
        w = f.getlength(text) + 60
        if e > 0:
            d.rounded_rectangle((x, 650 + dy, x + w, 650 + dy + 68), radius=34,
                                outline=rgba(col, e), width=2)
            d.text((x + 30, 650 + dy + 20), text, font=f, fill=rgba(CREAM, e))
        x += w + 22

    e, dy = appear(t, 1.75)
    if e > 0:
        d.text((MARGIN, 800 + dy), "MIT. Stdlib CLI. 85 tests.", font=font(40),
               fill=rgba(GRAY, e))


def scene_cli(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)
    kicker(d, t, "THE CLI", y=150)

    e, dy = appear(t, 0.25)
    if e > 0:
        f = fit_font("One stdlib CLI", W - 2 * MARGIN, 88, bold=True)
        d.text((MARGIN, 210 + dy), "One stdlib CLI", font=f, fill=rgba(CREAM, e))

    accent_rule(d, MARGIN, 335, 260, t, 0.45, YELLOW)

    rows = [
        ("resident.py manifest <repo>", "size, files, window fit"),
        ("resident.py map <repo>", "modules + numbered invariants"),
        ("resident.py pack <repo> --task ...", "one request for the whole repo"),
        ("resident.py check", "checkpoint contract"),
        ("resident.py verify --quotes", "citations grounded"),
    ]
    cmd_f, desc_f = font(34), font(30)
    desc_x = MARGIN + 830
    for i, (cmd, desc) in enumerate(rows):
        e, dy = appear(t, 0.70 + i * 0.28)
        if e <= 0:
            continue
        y = 430 + i * 92
        d.text((MARGIN, y + dy), cmd, font=cmd_f, fill=rgba(GRAY, e))
        d.text((desc_x, y + dy + 4), desc, font=desc_f, fill=rgba(CREAM, e))
        d.line((MARGIN, y + dy + 62, W - MARGIN, y + dy + 62),
               fill=rgba(HAIRLINE, e), width=1)

    e, dy = appear(t, 2.65)
    if e > 0:
        d.text((MARGIN, 920 + dy), "MIT. Stdlib only. 85 tests.", font=font(38),
               fill=rgba(GRAY, e))


def scene_fhevm(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)
    kicker(d, t, "A REAL RUN", y=150)

    e, dy = appear(t, 0.25)
    if e > 0:
        headline = "Recorded run: FHEVM, 781k tokens"
        f = fit_font(headline, W - 2 * MARGIN, 88, bold=True)
        d.text((MARGIN, 210 + dy), headline, font=f, fill=rgba(CREAM, e))

    accent_rule(d, MARGIN, 335, 260, t, 0.45, ORANGE)

    items = [
        ("156/168 files read in full", YELLOW),
        ("87/87 line citations valid", ORANGE),
        ("pre-registered key: 13/14 lexical", GREEN),
        ("13/14 strict, quote-grounded", BLUE),
    ]
    for i, (text, col) in enumerate(items):
        e, dy = appear(t, 0.75 + i * 0.30)
        if e <= 0:
            continue
        y = 430 + i * 100
        d.rectangle((MARGIN, y + dy + 17, MARGIN + 14, y + dy + 31),
                    fill=rgba(col, e))
        d.text((MARGIN + 50, y + dy), text, font=font(44), fill=rgba(CREAM, e))

    e, dy = appear(t, 2.40)
    if e > 0:
        d.text((MARGIN, 930 + dy), "one repo, one key, one scorer",
               font=font(34), fill=rgba(GRAY, e))


def scene_limits(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)
    kicker(d, t, "WHAT WE DO NOT CLAIM", y=150)

    e, dy = appear(t, 0.25)
    if e > 0:
        d.text((MARGIN, 220 + dy), "Honest limits", font=font(96, True),
               fill=rgba(CREAM, e))

    accent_rule(d, MARGIN, 355, 260, t, 0.45, ORANGE)

    items = [
        "no general baseline win -- n=1",
        "no scored benchmark on a real repo yet",
        "calibration is small and synthetic",
    ]
    for i, text in enumerate(items):
        e, dy = appear(t, 0.70 + i * 0.38)
        if e <= 0:
            continue
        y = 470 + i * 110
        d.rectangle((MARGIN, y + dy + 16, MARGIN + 12, y + dy + 28),
                    fill=rgba(GRAY, e))
        d.text((MARGIN + 44, y + dy), text, font=font(42), fill=rgba(CREAM, e))

    e, dy = appear(t, 2.10)
    if e > 0:
        note = "the protocol ships in the repo so you can rerun it"
        f = fit_font(note, W - 2 * MARGIN, 30)
        d.text((MARGIN, 880 + dy), note, font=f, fill=rgba(GRAY, e))


def scene_end(ov: Image.Image, t: float, dur: float) -> None:
    d = ImageDraw.Draw(ov)

    size, gap = 220, 6
    cell = size / 3
    x0, y0 = MARGIN, (H - size) // 2
    squares = [
        (0, 0, YELLOW),   # top-left
        (2, 0, ORANGE),   # top-right
        (1, 1, GRAY),     # centre
        (0, 2, GREEN),    # bottom-left
        (2, 2, BLUE),     # bottom-right
    ]
    for i, (gx, gy, col) in enumerate(squares):
        e, dy = appear(t, 0.20 + i * 0.10, 0.45)
        if e <= 0:
            continue
        x = x0 + gx * cell + gap / 2
        y = y0 + gy * cell + gap / 2 + dy
        s = cell - gap
        d.rounded_rectangle((x, y, x + s, y + s), radius=3, fill=rgba(col, e))

    e, dy = appear(t, 0.55)
    if e > 0:
        d.text((420, 430 + dy), "RESIDENT", font=font(104, True), fill=rgba(CREAM, e))

    accent_rule(d, 420, 568, 300, t, 0.75, YELLOW)

    e, dy = appear(t, 0.90)
    if e > 0:
        d.text((420, 610 + dy), REPO_URL, font=font(32),
               fill=rgba(GRAY, e))


SCENES = [
    {"id": "01-problem", "out": "seg-01", "slug": "problem", "dur": 5,
     "draw": scene_problem},
    {"id": "02-built", "out": "seg-02", "slug": "built", "dur": 6,
     "draw": scene_built},
    {"id": "03-workflow", "out": "seg-03", "slug": "workflow", "dur": 8,
     "draw": scene_workflow},
    {"id": "04-request", "out": "seg-04", "slug": "request", "dur": 8,
     "draw": scene_request},
    {"id": "04b-cli", "out": "seg-04b", "slug": "cli", "dur": 8,
     "draw": scene_cli},
    {"id": "05-measurement", "out": "seg-05", "slug": "measurement", "dur": 7,
     "draw": scene_measure},
    {"id": "06-result", "out": "seg-06", "slug": "result", "dur": 7,
     "draw": scene_result},
    {"id": "06b-fhevm", "out": "seg-06b", "slug": "fhevm", "dur": 8,
     "draw": scene_fhevm},
    {"id": "07-subq", "out": "seg-07", "slug": "subq", "dur": 5,
     "draw": scene_subq},
    {"id": "07b-limits", "out": "seg-07b", "slug": "limits", "dur": 6,
     "draw": scene_limits},
    {"id": "08-end", "out": "seg-08", "slug": "end", "dur": 6,
     "draw": scene_end},
]

TOTAL = sum(s["dur"] for s in SCENES)


def selected(scene: dict, only: set[str] | None) -> bool:
    if not only:
        return True
    return bool({scene["id"], scene["out"], scene["slug"]} & only)


# ------------------------------------------------------------------ render


def render_frame(scene: dict, t: float) -> Image.Image:
    base = background().convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    scene["draw"](ov, t, scene["dur"])
    frame = Image.alpha_composite(base, ov)
    fade = smoothstep(min(t / FADE, (scene["dur"] - t) / FADE))
    if fade < 1.0:
        frame = Image.blend(base, frame, fade)
    return frame.convert("RGB")


def _frames_root() -> Path:
    preferred = Path("/tmp/opencode")
    return preferred if preferred.is_dir() else Path(tempfile.gettempdir())


def preview(outdir: Path, only: set[str] | None = None) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    paths = []
    for scene in SCENES:
        if not selected(scene, only):
            continue
        img = render_frame(scene, scene["dur"] / 2)
        p = outdir / f"{scene['out']}-{scene['slug']}.png"
        img.save(p, compress_level=1)
        paths.append(p)
    return paths


def render_all(outdir: Path, only: set[str] | None = None) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    root = _frames_root()
    chosen = [s for s in SCENES if selected(s, only)]
    outputs = []
    for i, scene in enumerate(chosen):
        n = round(scene["dur"] * FPS)
        if n > 200:  # keep the disk promise: one scene of JPEGs at a time
            raise RuntimeError(f"scene {scene['out']} would leave {n} JPEGs on disk")
        frames = Path(tempfile.mkdtemp(prefix=f"film2d-{scene['out']}-", dir=root))
        out = outdir / f"{scene['out']}.mp4"
        try:
            for k in range(n):
                render_frame(scene, k / FPS).save(
                    frames / f"{k:05d}.jpg", quality=93, subsampling=0)
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error",
                 "-framerate", str(FPS), "-i", str(frames / "%05d.jpg"),
                 "-vf", "scale=in_range=full:out_range=limited,format=yuv420p",
                 "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                 "-pix_fmt", "yuv420p", "-color_range", "tv", "-r", str(FPS),
                 "-movflags", "+faststart", str(out)],
                check=True,
            )
        finally:
            shutil.rmtree(frames, ignore_errors=True)
        print(f"[{i + 1}/{len(chosen)}] {out}", flush=True)
        outputs.append(out)
    return outputs


# ------------------------------------------------------------------ cli


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Resident 2D segment renderer (1920x1080, 24 fps).")
    ap.add_argument("--preview", metavar="DIR",
                    help="write one midpoint PNG per scene into DIR")
    ap.add_argument("--outdir", metavar="DIR",
                    help="render the segments (seg-01.mp4 ... seg-08.mp4, "
                         "plus seg-04b/06b/07b) into DIR")
    ap.add_argument("--only", metavar="IDS",
                    help="comma-separated scene ids (e.g. 04b-cli,06b-fhevm) "
                         "to limit --preview/--outdir")
    args = ap.parse_args()
    if not args.preview and not args.outdir:
        ap.print_help()
        return 1

    only = None
    if args.only:
        only = {s.strip() for s in args.only.split(",") if s.strip()}
        known = {s["id"] for s in SCENES} | {s["out"] for s in SCENES} | {
            s["slug"] for s in SCENES}
        unknown = only - known
        if unknown:
            ap.error(f"unknown scene(s): {', '.join(sorted(unknown))}")

    if args.preview:
        for p in preview(Path(args.preview), only):
            print(p)
    if args.outdir:
        render_all(Path(args.outdir), only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
