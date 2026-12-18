#!/usr/bin/env python3
"""Ten 5-second style samples for the Resident demo.

Same content, same voice line, ten completely different design systems -- so the
choice is only about the look. Every sample is 1920x1080, 30fps.

Usage:
  python3 demo/style_lab.py --out-dir /data/workspace/demo-samples
  python3 demo/style_lab.py --no-tts --only 1,4,7
  python3 demo/style_lab.py --tts-bin /data/tmp/tts-venv/bin/edge-tts
"""

from __future__ import annotations

import argparse
import array
import math
import random
import subprocess
import sys
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1920, 1080, 30
DUR = 5.0
M = 120

BG = (11, 14, 20)
TEXT = (230, 234, 242)
DIM = (139, 149, 167)
ACCENT = (91, 141, 239)
GREEN = (63, 185, 80)
AMBER = (210, 153, 34)
RED = (248, 81, 73)

MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"

KICKER = "RESIDENT"
H1 = "the whole repo."
H2 = "one request."
STAT = "781k tokens  ·  168 files  ·  100% visible"

_fonts: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def F(path: str, size: int) -> ImageFont.FreeTypeFont:
    key = (path, size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(path, size)
    return _fonts[key]


def lerp(a, b, k):
    k = max(0.0, min(1.0, k))
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def ease(k: float) -> float:
    k = max(0.0, min(1.0, k))
    return 1 - (1 - k) ** 3


def appear(t: float, delay: float, dur: float = 0.45) -> float:
    return ease((t - delay) / dur)


def fade(color, k: float):
    return lerp((0, 0, 0), color, max(0.0, min(1.0, k)))


# --------------------------------------------------------------------------- texture


def solid(c):
    return Image.new("RGB", (W, H), c)


def vgrad(top, bottom):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        d.line([(0, y), (W, y)], fill=lerp(top, bottom, y / H))
    return img


def grain(img: Image.Image, amount: int = 12, alpha: float = 0.05, seed: int = 3) -> Image.Image:
    rnd = random.Random(seed)
    sw, sh = W // 3, H // 3
    small = Image.new("L", (sw, sh))
    small.putdata([128 + rnd.randint(-amount, amount) for _ in range(sw * sh)])
    noise = small.resize((W, H)).convert("RGB")
    return Image.blend(img, noise, alpha)


def vignette(img: Image.Image, strength: float = 0.55) -> Image.Image:
    sw, sh = 96, 54
    small = Image.new("L", (sw, sh))
    px = small.load()
    cx, cy = sw / 2, sh / 2
    for y in range(sh):
        for x in range(sw):
            dx, dy = (x - cx) / cx, (y - cy) / cy
            v = max(0.0, 1.0 - (dx * dx + dy * dy) * strength)
            px[x, y] = int(255 * v)
    mask = small.resize((W, H), Image.BILINEAR)
    return Image.composite(img, Image.new("RGB", (W, H), (0, 0, 0)), mask)


def grid(img: Image.Image, step: int = 80, color=(20, 26, 36), major: int = 5, major_color=None) -> Image.Image:
    d = ImageDraw.Draw(img)
    for x in range(0, W, step):
        c = major_color if (major_color and (x // step) % major == 0) else color
        d.line([(x, 0), (x, H)], fill=c)
    for y in range(0, H, step):
        c = major_color if (major_color and (y // step) % major == 0) else color
        d.line([(0, y), (W, y)], fill=c)
    return img


def radial_glow(base: Image.Image, center, radius: int, color, strength: float = 0.9) -> Image.Image:
    sw, sh = 160, 90
    small = Image.new("RGB", (sw, sh), (0, 0, 0))
    px = small.load()
    cx, cy = center[0] / W * sw, center[1] / H * sh
    rr = radius / W * sw
    for y in range(sh):
        for x in range(sw):
            dist = math.hypot(x - cx, y - cy)
            v = max(0.0, 1.0 - dist / max(1.0, rr)) ** 2 * strength
            px[x, y] = tuple(int(color[i] * v) for i in range(3))
    glow = small.resize((W, H), Image.BILINEAR)
    return Image.blend(base, Image.blend(base, glow, 0.85), 0.9)


# --------------------------------------------------------------------------- text


def tracked(d: ImageDraw.ImageDraw, xy, text: str, f, fill, tracking: float = 0):
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + tracking
    return x


def pop(base: Image.Image, xy, text: str, f, fill, scale: float = 1.0):
    bbox = f.getbbox(text)
    pad = 30
    tw, th = bbox[2] - bbox[0] + pad * 2, bbox[3] - bbox[1] + pad * 2
    layer = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((pad - bbox[0], pad - bbox[1]), text, font=f, fill=fill)
    if abs(scale - 1) > 0.01:
        layer = layer.resize((max(1, int(tw * scale)), max(1, int(th * scale))), Image.BICUBIC)
    base.paste(layer, (int(xy[0] - pad), int(xy[1] - pad)), layer)


def stamp(base: Image.Image, center, text: str, f, fg, angle: float = 7, pad: int = 30):
    bbox = f.getbbox(text)
    tw, th = bbox[2] - bbox[0] + pad * 2, bbox[3] - bbox[1] + pad * 2
    layer = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rectangle((0, 0, tw - 1, th - 1), outline=fg, width=6)
    d.text((pad - bbox[0], pad - bbox[1]), text, font=f, fill=fg)
    layer = layer.rotate(angle, expand=True, resample=Image.BICUBIC)
    base.paste(layer, (int(center[0] - layer.width / 2), int(center[1] - layer.height / 2)), layer)


# --------------------------------------------------------------------------- backgrounds

_BG: dict[str, Image.Image] = {}


def swiss_bg():
    if "swiss" not in _BG:
        _BG["swiss"] = grain(solid((244, 242, 236)), amount=8, alpha=0.04)
    return _BG["swiss"]


def terminal_bg():
    if "term" not in _BG:
        _BG["term"] = vignette(grid(vgrad((13, 17, 25), (8, 10, 15)), color=(19, 24, 34), major=0))
    return _BG["term"]


def data_bg():
    if "data" not in _BG:
        _BG["data"] = vignette(grid(solid((13, 16, 22)), step=120, color=(19, 23, 31), major=0), 0.4)
    return _BG["data"]


def kinetic_bg():
    if "kinetic" not in _BG:
        _BG["kinetic"] = vignette(solid((7, 8, 10)), 0.5)
    return _BG["kinetic"]


def cine_bg():
    if "cine" not in _BG:
        _BG["cine"] = vignette(vgrad((17, 20, 28), (4, 5, 7)), 0.7)
    return _BG["cine"]


def glass_bg():
    if "glass" not in _BG:
        base = vgrad((7, 10, 20), (5, 7, 14))
        base = radial_glow(base, (600, 300), 900, (30, 60, 140), 1.0)
        base = radial_glow(base, (1450, 800), 800, (70, 40, 130), 0.8)
        _BG["glass"] = grain(base, amount=10, alpha=0.04)
    return _BG["glass"]


def blueprint_bg():
    if "bp" not in _BG:
        _BG["bp"] = grid(solid((8, 19, 31)), step=40, color=(13, 33, 49), major=5, major_color=(19, 52, 72))
    return _BG["bp"]


def brutal_bg():
    if "brutal" not in _BG:
        _BG["brutal"] = grain(solid((242, 242, 236)), amount=8, alpha=0.04, seed=9)
    return _BG["brutal"]


def editorial_bg():
    if "edit" not in _BG:
        _BG["edit"] = grain(solid((243, 237, 226)), amount=9, alpha=0.05, seed=11)
    return _BG["edit"]


def sculpture_bg():
    if "sculpt" not in _BG:
        _BG["sculpt"] = vignette(solid((8, 9, 12)), 0.75)
    return _BG["sculpt"]


# --------------------------------------------------------------------------- styles


def st_swiss(t: float) -> Image.Image:
    img = swiss_bg().copy()
    d = ImageDraw.Draw(img)
    ink = (24, 23, 21)
    red = (226, 58, 42)
    d.line([(M, 100), (W - M, 100)], fill=ink, width=2)
    tracked(d, (M, 124), KICKER, F(SANS_B, 22), ink, 9)
    d.text((W - M - 90, 120), "01 / 10", font=F(MONO, 20), fill=ink)

    for i, line in enumerate([H1, H2]):
        k = appear(t, 0.5 + i * 0.18, 0.55)
        if k > 0:
            y = 280 + i * 165 + (1 - k) * 50
            d.text((M - 4, y), line, font=F(SANS_B, 138), fill=ink)

    w = 760 * ease((t - 1.6) / 0.7)
    if w > 0:
        d.rectangle((M, 640, M + w, 656), fill=red)
    k = appear(t, 2.6)
    if k > 0:
        d.text((M, 760), STAT, font=F(MONO, 30), fill=lerp(swiss_bg().getpixel((0, 0)), ink, k))
    d.rectangle((W - M - 44, 170, W - M, 214), fill=red)
    return img


def st_terminal(t: float) -> Image.Image:
    img = terminal_bg().copy()
    d = ImageDraw.Draw(img)
    box = (160, 140, 1760, 940)
    d.rounded_rectangle((box[0], box[1] + 18, box[2], box[3] + 18), radius=20, fill=(4, 6, 10))
    d.rounded_rectangle(box, radius=20, fill=(13, 17, 25), outline=(42, 52, 68), width=2)
    d.line([(box[0], box[1] + 58), (box[2], box[1] + 58)], fill=(42, 52, 68), width=2)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse((box[0] + 26 + i * 26, box[1] + 22, box[0] + 38 + i * 26, box[1] + 34), fill=c)
    d.text((box[0] + 130, box[1] + 18), "resident -- pack -- ~/repo", font=F(MONO, 19), fill=DIM)
    d.text((box[2] - 120, box[1] + 18), "4M", font=F(MONO, 19), fill=DIM)

    y = 270
    cmd = 'resident pack ~/repo --task "the whole repo"'
    typed = cmd[: int(max(0.0, t - 0.4) * 40)]
    d.text((230, y), "$", font=F(MONO_B, 34), fill=GREEN)
    d.text((266, y), typed, font=F(MONO, 34), fill=TEXT)
    if int(t * 2) % 2 == 0:
        cx = 266 + d.textlength(typed, font=F(MONO, 34))
        d.rectangle((cx + 4, y + 4, cx + 22, y + 36), fill=ACCENT)

    lines = [
        ("reading 168 files", DIM, 1.9),
        ("packed 781.3k tokens", GREEN, 2.5),
        ("one request -> prompt.md", ACCENT, 3.1),
    ]
    for i, (txt, col, delay) in enumerate(lines):
        k = appear(t, delay)
        if k > 0:
            d.text((266, y + 90 + i * 58), txt, font=F(MONO, 30), fill=lerp((8, 10, 15), col, k))

    d.text((1330, 660), "4M", font=F(MONO_B, 170), fill=(19, 25, 36))
    d.text((1342, 840), "window", font=F(MONO, 22), fill=(30, 38, 52))
    return img


def st_data(t: float) -> Image.Image:
    img = data_bg().copy()
    d = ImageDraw.Draw(img)
    v = int(100 * ease(t / 2.2))
    d.text((M, 120), "context coverage", font=F(MONO, 24), fill=DIM)
    d.text((M - 6, 170), f"{v}%", font=F(MONO_B, 210), fill=TEXT)
    d.text((M + 10, 400), "of the repository visible to the model", font=F(SANS, 36), fill=DIM)

    rows = [("rag-topk", 0.018, "1 file of 168", RED), ("200k window", 0.256, "137 files", AMBER), ("resident 4M", 1.0, "168 files", GREEN)]
    x0, x1 = 520, 1580
    for i, (label, val, note, col) in enumerate(rows):
        y = 540 + i * 110
        d.text((M, y + 4), label, font=F(MONO, 27), fill=TEXT)
        d.rounded_rectangle((x0, y, x1, y + 38), radius=19, fill=(27, 32, 41))
        w = (x1 - x0) * val * ease((t - 1.0 - i * 0.35) / 1.1)
        if w > 0:
            d.rounded_rectangle((x0, y, x0 + max(10, w), y + 38), radius=19, fill=col)
        d.text((x1 + 22, y - 2), f"{val * 100:.1f}%", font=F(MONO_B, 28), fill=col)
        d.text((x0 + 14, y + 46), note, font=F(MONO, 18), fill=DIM)

    k = appear(t, 3.9)
    if k > 0:
        d.text((M, 900), "the whole repo wins.", font=F(SANS_B, 58), fill=lerp(data_bg().getpixel((0, 0)), TEXT, k))
    return img


def st_kinetic(t: float) -> Image.Image:
    img = kinetic_bg().copy()
    d = ImageDraw.Draw(img)
    phases = [
        (0.0, "a"),
        (1.25, "b"),
        (2.5, "c"),
        (3.75, "d"),
    ]
    idx = 0
    for i, (start, _) in enumerate(phases):
        if t >= start:
            idx = i
    start = phases[idx][0]
    local = t - start
    popk = 0.94 + 0.06 * ease(local / 0.18)

    if idx == 0:
        d.text((M, 120), "the", font=F(MONO, 38), fill=DIM)
        pop(img, (M - 20, 250), "WHOLE", F(SANS_B, 270), TEXT, popk)
        d.text((M + 10, 640), "repo", font=F(MONO, 44), fill=ACCENT)
        d.text((M + 10, 720), "is a memory problem", font=F(MONO, 36), fill=DIM)
    elif idx == 1:
        pop(img, (M - 20, 240), "REPO", F(SANS_B, 280), (0, 0, 0), popk)
        d.text((M + 2, 250), "REPO", font=F(SANS_B, 280), fill=TEXT, stroke_width=3, stroke_fill=TEXT)
        d.text((M + 10, 620), "not a search problem", font=F(MONO, 40), fill=ACCENT)
        d.text((M + 10, 700), "you can't cite what you never saw", font=F(MONO, 30), fill=DIM)
    elif idx == 2:
        pop(img, (M - 20, 300), "ONE", F(SANS_B, 200), TEXT, popk)
        d.line([(M, 560), (W - M, 560)], fill=ACCENT, width=3)
        d.text((W - M - d.textlength("REQUEST", font=F(SANS_B, 200)), 620), "REQUEST", font=F(SANS_B, 200), fill=ACCENT)
        d.text((M, 860), "no chunks. no summaries. no lost callers.", font=F(MONO, 30), fill=DIM)
    else:
        tracked(d, (M, 330), "RESIDENT", F(MONO_B, 96), TEXT, 24)
        d.text((M + 4, 480), STAT, font=F(MONO, 32), fill=DIM)
        d.rectangle((M + 4, 560, M + 160, 566), fill=ACCENT)

    if local < 0.07 and idx > 0:
        img = Image.blend(img, Image.new("RGB", (W, H), (255, 255, 255)), 0.35 * (1 - local / 0.07))
    return img


def st_cine(t: float) -> Image.Image:
    img = cine_bg().copy()
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 110), fill=(0, 0, 0))
    d.rectangle((0, H - 110, W, H), fill=(0, 0, 0))

    track = 6 + 20 * ease(t / 2.2)
    label = "RESIDENT"
    total = sum(d.textlength(c, font=F(SANS, 24)) + track for c in label)
    tracked(d, ((W - total) / 2, 300), label, F(SANS, 24), DIM, track)

    k1 = appear(t, 0.4, 0.8)
    d.text(((W - d.textlength(H1, font=F(SERIF, 112))) / 2, 400), H1, font=F(SERIF, 112), fill=lerp((0, 0, 0), TEXT, k1))
    k2 = appear(t, 1.4, 0.8)
    d.text(((W - d.textlength(H2, font=F(SANS, 112))) / 2, 550), H2, font=F(SANS, 112), fill=lerp((0, 0, 0), ACCENT, k2))

    lw = 420 * ease((t - 2.4) / 0.8)
    if lw > 0:
        d.line([((W - lw) / 2, 730), ((W + lw) / 2, 730)], fill=DIM, width=2)

    k3 = appear(t, 3.2)
    if k3 > 0:
        d.text(((W - d.textlength(STAT, font=F(MONO, 22))) / 2, 780), STAT, font=F(MONO, 22), fill=lerp((0, 0, 0), DIM, k3))
    return img


def st_glass(t: float) -> Image.Image:
    img = glass_bg().copy()
    card = (420, 240, 1500, 840)
    yoff = int((1 - ease(t / 0.7)) * 50)
    card = (card[0], card[1] + yoff, card[2], card[3] + yoff)

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for i, a in [(26, 26), (16, 34), (8, 30)]:
        od.rounded_rectangle((card[0] - i, card[1] - i + 24, card[2] + i, card[3] + i + 24), radius=30 + i, fill=(0, 0, 0, a))
    img.paste(overlay, (0, 0), overlay)

    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.rounded_rectangle(card, radius=30, fill=(255, 255, 255, 16), outline=(255, 255, 255, 46), width=2)
    ld.line([(card[0] + 30, card[1] + 2), (card[2] - 30, card[1] + 2)], fill=(255, 255, 255, 70), width=2)

    # moving sheen inside the card
    if t > 2.0:
        p = ease((t - 2.0) / 1.2)
        x = card[0] - 300 + p * (card[2] - card[0] + 600)
        sheen = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sheen)
        sd.polygon([(x, card[1]), (x + 160, card[1]), (x - 40, card[3]), (x - 200, card[3])], fill=(255, 255, 255, 12))
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).rounded_rectangle(card, radius=30, fill=255)
        layer = Image.composite(layer, Image.new("RGBA", (W, H), (0, 0, 0, 0)), mask)
        layer.alpha_composite(Image.composite(sheen, Image.new("RGBA", (W, H), (0, 0, 0, 0)), mask))
    img.paste(layer, (0, 0), layer)

    d = ImageDraw.Draw(img)
    k = appear(t, 0.2)
    if k > 0:
        d.rounded_rectangle((card[0] + 60, card[1] + 60, card[0] + 300, card[1] + 116), radius=28, outline=lerp((7, 10, 20), (255, 255, 255), k), width=2)
        d.text((card[0] + 94, card[1] + 74), "4M context", font=F(MONO, 24), fill=lerp((7, 10, 20), (169, 193, 255), k))

    k1 = appear(t, 0.55)
    if k1 > 0:
        d.text((card[0] + 60, card[1] + 190), H1, font=F(SANS_B, 92), fill=lerp((7, 10, 20), TEXT, k1))
    k2 = appear(t, 0.85)
    if k2 > 0:
        d.text((card[0] + 60, card[1] + 300), H2, font=F(SANS_B, 92), fill=lerp((7, 10, 20), (169, 193, 255), k2))

    k3 = appear(t, 1.3)
    if k3 > 0:
        for i, s in enumerate(["168 files", "781k tokens", "100% visible"]):
            x = card[0] + 60 + i * 320
            d.text((x, card[1] + 470), s, font=F(MONO, 24), fill=lerp((7, 10, 20), DIM, k3))
    return img


def st_blueprint(t: float) -> Image.Image:
    img = blueprint_bg().copy()
    d = ImageDraw.Draw(img)
    line = (127, 209, 232)
    d.text((M, 80), "RESIDENT / CONTEXT PLAN", font=F(MONO, 22), fill=line)
    d.text((W - M - 220, 80), "SHEET 01", font=F(MONO, 22), fill=(70, 120, 140))

    box = (760, 420, 1160, 660)
    k = ease(t / 0.5)
    if k > 0:
        d.rectangle(box, outline=lerp((8, 19, 31), line, k), width=2)
    d.text((820, 520), "repo/", font=F(MONO, 40), fill=TEXT)
    d.text((820, 570), "168 files", font=F(MONO, 22), fill=(70, 120, 140))

    callouts = [
        ((760, 420), (420, 300), (150, 268), "168 source files"),
        ((1160, 420), (1500, 300), (1540, 268), "781k tokens"),
        ((760, 660), (420, 780), (150, 748), "window: 4M"),
        ((1160, 660), (1500, 780), (1540, 748), "resident: 100%"),
    ]
    for i, (a, b, label_at, label) in enumerate(callouts):
        p = ease((t - 0.4 - i * 0.35) / 0.6)
        if p <= 0:
            continue
        ex = a[0] + (b[0] - a[0]) * p
        ey = a[1] + (b[1] - a[1]) * p
        d.line([a, (ex, ey)], fill=line, width=2)
        d.ellipse((a[0] - 4, a[1] - 4, a[0] + 4, a[1] + 4), fill=line)
        if p >= 1:
            d.ellipse((b[0] - 4, b[1] - 4, b[0] + 4, b[1] + 4), fill=line)
            d.text(label_at, label, font=F(MONO, 24), fill=TEXT)

    p = ease((t - 2.2) / 0.8)
    if p > 0:
        y = 820
        d.line([(760, y), (760 + 400 * p, y)], fill=(210, 153, 34), width=2)
        for x in (760, 1160):
            d.line([(x, y - 10), (x, y + 10)], fill=(210, 153, 34), width=2)
        d.text((860, y + 16), "ONE REQUEST", font=F(MONO, 22), fill=(210, 153, 34))

    cx = 760 + (math.sin(t * 1.3) * 0.5 + 0.5) * 400
    d.line([(cx, 400), (cx, 410)], fill=(210, 153, 34), width=2)
    d.line([(cx, 670), (cx, 680)], fill=(210, 153, 34), width=2)
    return img


def st_brutal(t: float) -> Image.Image:
    img = brutal_bg().copy()
    d = ImageDraw.Draw(img)
    ink = (12, 12, 12)
    acid = (232, 255, 58)
    d.rectangle((0, 0, W - 1, H - 1), outline=ink, width=14)
    d.text((70, 60), "RESIDENT / STYLE TEST", font=F(MONO_B, 24), fill=ink)

    pop(img, (60, 120), "WHOLE", F(SANS_B, 260), ink, 0.96 + 0.04 * ease(t / 0.15))
    pop(img, (60, 380), "REPO", F(SANS_B, 260), ink, 0.96 + 0.04 * ease((t - 0.15) / 0.15))

    if t > 1.0:
        k = ease((t - 1.0) / 0.12)
        w = 720 * k
        d.rectangle((1000, 420, 1000 + w, 640), fill=ink)
        if k > 0.5:
            d.text((1040, 470), "NO", font=F(SANS_B, 120), fill=acid)
            d.text((1040, 570), "CHUNKS", font=F(SANS_B, 96), fill=acid)

    if t > 2.3:
        d.rectangle((0, 760, W, 880), fill=ink)
        d.text((70, 790), "ONE REQUEST", font=F(SANS_B, 72), fill=acid)
        d.text((W - 340, 806), "-> 4M", font=F(MONO_B, 44), fill=acid)

    if t > 3.2:
        stamp(img, (1520, 220), "168 FILES", F(MONO_B, 34), ink, angle=9)

    d.text((70, 960), STAT, font=F(MONO, 26), fill=ink)
    if 2.28 < t < 2.36 or 0.98 < t < 1.04:
        img = Image.new("RGB", (W, H), ink)
    return img


def st_editorial(t: float) -> Image.Image:
    img = editorial_bg().copy()
    d = ImageDraw.Draw(img)
    ink = (28, 26, 23)
    ox = (122, 46, 46)

    d.line([(M, 90), (W - M, 90)], fill=ink, width=2)
    d.line([(M, 128), (W - M, 128)], fill=ink, width=1)
    tracked(d, (M, 100), "RESIDENT", F(SERIF_B, 24), ink, 10)
    d.text((W - M - 100, 100), "No. 01", font=F(MONO, 20), fill=ink)

    k1 = appear(t, 0.3, 0.7)
    d.text((M, 210), "the whole repo,", font=F(SERIF, 104), fill=lerp(editorial_bg().getpixel((0, 0)), ink, k1))
    k2 = appear(t, 0.7, 0.7)
    d.text((M + 120, 340), "in one request.", font=F(SERIF, 104), fill=lerp(editorial_bg().getpixel((0, 0)), ox, k2))

    rule_h = 520 * ease((t - 1.2) / 0.8)
    d.line([(1280, 210), (1280, 210 + rule_h)], fill=ink, width=1)
    notes = ["168 files", "781k tokens", "100% visible", "no chunks"]
    for i, n in enumerate(notes):
        k = appear(t, 1.4 + i * 0.3)
        if k > 0:
            d.rectangle((1320, 220 + i * 70, 1328, 228 + i * 70), fill=lerp(editorial_bg().getpixel((0, 0)), ox, k))
            d.text((1348, 208 + i * 70), n, font=F(MONO, 22), fill=lerp(editorial_bg().getpixel((0, 0)), ink, k))

    k = appear(t, 3.2)
    if k > 0:
        d.line([(M, 900), (W - M, 900)], fill=lerp(editorial_bg().getpixel((0, 0)), ink, k), width=1)
        d.text((M, 920), "a workflow for long-context agents", font=F(MONO, 20), fill=ink)
        d.text((W - M - 40, 920), "01", font=F(MONO, 20), fill=ink)
    return img


def st_sculpture(t: float) -> Image.Image:
    img = sculpture_bg().copy()
    d = ImageDraw.Draw(img)
    cx, cy, R = W // 2, 500, 300

    for i in range(72):
        ang = math.radians(i * 5 - 90)
        r1 = R + 26
        r2 = R + (44 if i % 6 == 0 else 34)
        col = (52, 60, 76) if i % 6 else (94, 104, 124)
        d.line([(cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)), (cx + r2 * math.cos(ang), cy + r2 * math.sin(ang))], fill=col, width=2)

    d.ellipse((cx - R, cy - R, cx + R, cy + R), outline=(34, 40, 52), width=2)
    p = ease(t / 3.2)
    if p > 0:
        d.arc((cx - R, cy - R, cx + R, cy + R), -90, -90 + 360 * p, fill=ACCENT, width=6)
        ang = math.radians(-90 + 360 * p)
        px, py = cx + R * math.cos(ang), cy + R * math.sin(ang)
        d.ellipse((px - 9, py - 9, px + 9, py + 9), fill=(200, 220, 255))

    for j in range(3):
        off = t * 24 + j * 120
        d.arc((cx - R + 60, cy - R + 60, cx + R - 60, cy + R - 60), off, off + 60, fill=(40, 48, 62), width=2)

    v = int(781300 * ease(t / 3.2))
    label = f"{v:,}"
    d.text((cx - d.textlength(label, font=F(MONO_B, 84)) / 2, cy - 70), label, font=F(MONO_B, 84), fill=TEXT)
    sub = "tokens resident"
    d.text((cx - d.textlength(sub, font=F(MONO, 26)) / 2, cy + 30), sub, font=F(MONO, 26), fill=DIM)

    k = appear(t, 3.7)
    if k > 0:
        tracked(d, (cx - 130, 900), "RESIDENT", F(MONO_B, 30), lerp((8, 9, 12), TEXT, k), 12)
    return img


STYLES = [
    ("01-swiss-editorial", st_swiss),
    ("02-terminal-native", st_terminal),
    ("03-data-viz", st_data),
    ("04-kinetic-type", st_kinetic),
    ("05-cinematic-letterbox", st_cine),
    ("06-soft-glass", st_glass),
    ("07-blueprint-technical", st_blueprint),
    ("08-brutalist-acid", st_brutal),
    ("09-warm-editorial", st_editorial),
    ("10-mono-sculpture", st_sculpture),
]


# --------------------------------------------------------------------------- audio


def media_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)]
    )
    return float(out.strip())


def make_voice(tts_bin: str, voice: str, out: Path) -> Path:
    text = "Resident. The whole repo. One request."
    mp3 = out / "vo.mp3"
    if mp3.exists() and mp3.stat().st_size > 0:
        return mp3
    subprocess.run([tts_bin, "--voice", voice, "--text", text, "--write-media", str(mp3)], check=True, capture_output=True)
    return mp3


def make_mix(mp3: Path, out_wav: Path, total: float = DUR, sr: int = 24000) -> None:
    n = int(total * sr)
    buf = array.array("h", [0]) * n
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(mp3), "-f", "s16le", "-ac", "1", "-ar", str(sr), "-"])
    samples = array.array("h")
    samples.frombytes(raw)
    off = int(0.7 * sr)
    for i, s in enumerate(samples):
        j = off + i
        if j >= n:
            break
        v = buf[j] + s
        buf[j] = -32768 if v < -32768 else 32767 if v > 32767 else v
    with wave.open(str(out_wav), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(buf.tobytes())


# --------------------------------------------------------------------------- output


def encode(fn, out: Path, audio: Path | None, fps: int) -> None:
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
    ]
    if audio:
        cmd += ["-i", str(audio)]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p"]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += ["-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for i in range(int(DUR * fps)):
        proc.stdin.write(fn(i / fps).tobytes())
    proc.stdin.close()
    proc.wait()


def contact_sheet(out: Path) -> None:
    cols, rows = 5, 2
    tw, th = 384, 216
    sheet = Image.new("RGB", (cols * tw, rows * (th + 34) + 20), (10, 12, 16))
    d = ImageDraw.Draw(sheet)
    for i, (name, fn) in enumerate(STYLES):
        r, c = divmod(i, cols)
        img = fn(2.6).resize((tw, th), Image.LANCZOS)
        x, y = c * tw, 10 + r * (th + 34)
        sheet.paste(img, (x, y))
        d.text((x + 8, y + th + 6), name, font=F(MONO, 16), fill=TEXT)
    sheet.save(out)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out-dir", default="/data/workspace/demo-samples")
    p.add_argument("--tts-bin", default="edge-tts")
    p.add_argument("--voice", default="en-US-AndrewNeural")
    p.add_argument("--no-tts", action="store_true")
    p.add_argument("--only", default="", help="comma-separated style numbers, e.g. 1,4,7")
    p.add_argument("--fps", type=int, default=FPS)
    args = p.parse_args()

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    audio_dir = out / "audio"
    audio_dir.mkdir(exist_ok=True)

    audio = None
    if not args.no_tts:
        mp3 = make_voice(args.tts_bin, args.voice, audio_dir)
        audio = audio_dir / "mix.wav"
        make_mix(mp3, audio)
        print(f"voice: {media_duration(mp3):.1f}s  mix: {audio}", file=sys.stderr)

    only = {int(x) for x in args.only.split(",") if x.strip().isdigit()} if args.only else None
    rendered = []
    for i, (name, fn) in enumerate(STYLES, 1):
        if only and i not in only:
            continue
        target = out / f"style-{name}.mp4"
        encode(fn, target, audio, args.fps)
        rendered.append(target)
        print(f"wrote {target}", file=sys.stderr)

    contact_sheet(out / "contact-sheet.png")
    print(f"wrote {out / 'contact-sheet.png'}", file=sys.stderr)

    if len(rendered) > 1:
        listing = out / "concat.txt"
        listing.write_text("".join(f"file '{r.name}'\n" for r in rendered))
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(out / "sampler.mp4")],
            check=True,
        )
        print(f"wrote {out / 'sampler.mp4'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
