#!/usr/bin/env python3
"""Resident brand film: ~90 seconds, SubQ palette, voice-over.

Editorial Swiss layout with brutalist scale, smooth mask reveals, real numbers.
Renders 1920x1080 H.264 + AAC.

Usage:
  python3 demo/brand_film.py --out /data/workspace/resident-brand-film.mp4
  python3 demo/brand_film.py --no-tts --out /data/tmp/brand-preview.mp4

Requires Pillow, ffmpeg, ffprobe; edge-tts for the voice.
Set REPO_URL before the final cut.
"""

from __future__ import annotations

import argparse
import array
import hashlib
import subprocess
import sys
import textwrap
import time
import wave
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from style_lab import F, appear, ease, grain, lerp, solid, tracked, vignette  # noqa: E402

W, H, FPS = 1920, 1080, 30
REPO_URL = "github.com/tejas0111/resident"

CREAM = (244, 241, 236)
INK = (17, 17, 17)
BLUE = (8, 52, 188)
ORANGE = (235, 82, 30)
YELLOW = (255, 226, 55)
GREEN = (63, 125, 49)
GRAY = (153, 148, 137)
MUTED = (110, 106, 99)
DARK = (12, 13, 14)
WHITE = (250, 249, 246)

MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

HERE = Path(__file__).resolve().parent
OC_ICON = HERE / "assets" / "opencode-favicon.png"

_BG: dict[str, Image.Image] = {}


def cream_bg() -> Image.Image:
    if "cream" not in _BG:
        _BG["cream"] = grain(solid(CREAM), amount=7, alpha=0.035)
    return _BG["cream"]


def dark_bg() -> Image.Image:
    if "dark" not in _BG:
        _BG["dark"] = grain(vignette(solid((11, 12, 13)), 0.6), amount=8, alpha=0.045)
    return _BG["dark"]


SUBQ = [(0, 0, YELLOW), (1, 1, GRAY), (2, 0, ORANGE), (0, 2, GREEN), (2, 2, BLUE)]


def subq_mark(base: Image.Image, x: float, y: float, size: float, k: float = 1.0) -> None:
    d = ImageDraw.Draw(base)
    u = size / 3
    for i, (gx, gy, col) in enumerate(SUBQ):
        kk = max(0.0, min(1.0, k * 3 - i))
        if kk <= 0:
            continue
        d.rectangle((x + gx * u, y + gy * u, x + (gx + 1) * u - 2, y + (gy + 1) * u - 2), fill=lerp((0, 0, 0), col, kk))


def clip_line(base: Image.Image, xy, text: str, f, fill, p: float, rise: float = 60) -> None:
    """Mask reveal: text rises into a fixed clipping box."""
    if p <= 0:
        return
    p = min(1.0, p)
    bbox = f.getbbox(text)
    tw, th = bbox[2] - bbox[0] + 60, bbox[3] - bbox[1] + 60
    layer = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((30 - bbox[0], 30 - bbox[1] + (1 - p) * rise), text, font=f, fill=fill)
    mask = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(mask).rectangle((0, 0, tw, 30 + bbox[3] * (0.55 + 0.45 * p)), fill=255)
    visible = Image.composite(layer, Image.new("RGBA", (tw, th), (0, 0, 0, 0)), mask)
    base.paste(visible, (int(xy[0] - 30), int(xy[1] - 30)), visible)


def rule(d: ImageDraw.ImageDraw, x0: float, y: float, x1: float, color=INK, width: int = 2) -> None:
    if x1 > x0:
        d.line([(x0, y), (x1, y)], fill=color, width=width)


def kicker(d: ImageDraw.ImageDraw, xy, text: str, color=MUTED) -> None:
    tracked(d, xy, text.upper(), F(MONO, 18), color, 4)


def card(base: Image.Image, box, radius: int = 18, fill=WHITE) -> None:
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i, a in [(26, 8), (16, 10), (8, 12)]:
        d.rounded_rectangle((box[0] - i, box[1] - i + 12, box[2] + i, box[3] + i + 12), radius=radius + i, fill=(0, 0, 0, a))
    base.paste(layer, (0, 0), layer)
    ImageDraw.Draw(base).rounded_rectangle(box, radius=radius, fill=fill, outline=(222, 218, 210), width=1)


def oc_chip(base: Image.Image, x: float, y: float, k: float = 1.0) -> float:
    d = ImageDraw.Draw(base)
    chip = (x, y, x + 330, y + 64)
    d.rounded_rectangle(chip, radius=32, fill=lerp(DARK, CREAM, k))
    if OC_ICON.exists():
        icon = Image.open(OC_ICON).convert("RGBA").resize((40, 40), Image.LANCZOS)
        base.paste(icon, (int(x + 22), int(y + 12)), icon)
    d.text((x + 76, y + 16), "opencode", font=F(MONO_B, 30), fill=lerp(DARK, INK, k))
    return chip[2]


# --------------------------------------------------------------------------- scenes


def s1(t: float, dur: float) -> Image.Image:
    img = dark_bg().copy()
    d = ImageDraw.Draw(img)
    subq_mark(img, 120, 110, 60, appear(t, 0.1, 0.5))
    d.text((204, 114), "SubQ", font=F(SANS_B, 46), fill=CREAM)
    clip_line(img, (108, 300), "4M", F(SANS_B, 420), CREAM, appear(t, 0.5, 0.8), rise=150)
    d.text((132, 770), "tokens. one request.", font=F(MONO, 38), fill=GRAY)
    w = 1100 * ease((t - 1.4) / 0.9)
    rule(d, 120, 860, 120 + w, CREAM, 2)
    d.text((120, 900), "CONTEXTMAXXING 2026  ·  BEST AGENT WORKFLOW", font=F(MONO, 18), fill=GRAY)
    return img


def s2(t: float, dur: float) -> Image.Image:
    img = cream_bg().copy()
    d = ImageDraw.Draw(img)
    kicker(d, (120, 100), "the window")
    v = int(4_000_000 * ease(t / 2.0))
    d.text((108, 150), f"{v:,}", font=F(SANS_B, 190), fill=INK)
    d.text((120, 380), "tokens in a single request", font=F(MONO, 30), fill=MUTED)

    cards = [
        ("01", "a whole repository", "168 files · 781k tokens"),
        ("02", "a full agent run", "multi-day history"),
        ("03", "years of filings", "entire document sets"),
    ]
    for i, (n, title, sub) in enumerate(cards):
        k = appear(t, 1.2 + i * 0.25, 0.5)
        if k <= 0:
            continue
        y = 550 + i * 130
        rule(d, 120, y - 18, 120 + 1560 * k, INK, 1)
        d.text((120, y), n, font=F(MONO, 22), fill=ORANGE)
        d.text((240, y - 14), title, font=F(SANS_B, 46), fill=INK)
        d.text((1050, y), sub, font=F(MONO, 24), fill=MUTED)
    return img


def s3(t: float, dur: float) -> Image.Image:
    img = dark_bg().copy()
    d = ImageDraw.Draw(img)
    kicker(d, (120, 100), "retrieval-first", GRAY)
    pct = 1.8 * ease(t / 1.2)
    d.text((106, 150), f"{pct:.1f}%", font=F(SANS_B, 330), fill=ORANGE)
    d.text((132, 540), "of a real repository", font=F(SANS, 44), fill=CREAM)
    d.text((132, 600), "reaches a top-k retriever", font=F(SANS, 44), fill=CREAM)

    for i in range(168):
        r, c = divmod(i, 24)
        x, y = 120 + c * 38, 730 + r * 30
        k = ease((t - 0.6 - i * 0.003) / 0.4)
        if k <= 0:
            continue
        hot = i == 96
        d.rectangle((x, y, x + 26, y + 16), fill=ORANGE if hot else lerp(DARK, (46, 48, 50), k))
    d.text((120, 960), "1 file of 168  ·  you can't cite what you never saw.", font=F(MONO, 24), fill=GRAY)
    return img


def s4(t: float, dur: float) -> Image.Image:
    img = cream_bg().copy()
    d = ImageDraw.Draw(img)
    kicker(d, (120, 100), "the product")
    clip_line(img, (108, 150), "resident", F(SANS_B, 230), INK, appear(t, 0.2, 0.7), rise=90)
    cw = d.textlength("resident", font=F(SANS_B, 230))
    if int(t * 2) % 2 == 0 or t < 1.0:
        d.rectangle((110 + cw + 18, 190, 110 + cw + 66, 360), fill=ORANGE)
    d.text((124, 450), "a whole-repo workflow for SubQ Savant", font=F(SANS, 42), fill=INK)

    steps = [("01", "load", "the whole artifact"), ("02", "map", "modules + invariants"), ("03", "verify", "against the whole")]
    for i, (n, title, sub) in enumerate(steps):
        k = appear(t, 1.2 + i * 0.25, 0.5)
        if k <= 0:
            continue
        x = 120 + i * 560
        rule(d, x, 600, x + 460 * k, INK, 2)
        d.text((x, 622), n, font=F(MONO, 22), fill=ORANGE)
        d.text((x, 664), title, font=F(SANS_B, 52), fill=INK)
        d.text((x, 736), sub, font=F(MONO, 24), fill=MUTED)
    d.text((120, 900), "MIT  ·  stdlib CLI  ·  56 tests", font=F(MONO, 20), fill=GRAY)
    return img


def s5(t: float, dur: float) -> Image.Image:
    img = cream_bg().copy()
    d = ImageDraw.Draw(img)
    kicker(d, (120, 100), "the loop")
    box = (120, 170, 1150, 790)
    card(img, box)
    d.text((box[0] + 48, box[1] + 28), "resident -- terminal", font=F(MONO, 18), fill=MUTED)
    d.line([(box[0], box[1] + 68), (box[2], box[1] + 68)], fill=(225, 221, 213), width=1)

    lines = [
        ("$ resident.py manifest ~/repo --window 4000000", INK, 0.3),
        ("168 files   ~781.3k tokens", MUTED, 1.4),
        ("19.5% of 4M   [Green]", GREEN, 2.0),
        ('$ resident.py pack ~/repo --task "map every auth path"', INK, 3.0),
        ("packed 168 files -> prompt.md", GREEN, 4.4),
        ("one request. no chunks.", BLUE, 5.0),
    ]
    y = box[1] + 120
    for txt, col, delay in lines:
        k = appear(t, delay)
        if k <= 0:
            break
        d.text((box[0] + 48, y), txt, font=F(MONO, 24), fill=lerp(CREAM, col, k))
        y += 64 if txt.startswith("$") else 50

    steps = ["size", "ingest", "map", "plan", "act", "verify", "checkpoint"]
    cur = min(6, int(max(0.0, t - 0.5) / 1.5))
    for i, step in enumerate(steps):
        y = 220 + i * 76
        active = i == cur
        d.text((1240, y), f"0{i + 1}", font=F(MONO, 18), fill=ORANGE if active else GRAY)
        d.text((1290, y - 10), step, font=F(MONO_B if active else MONO, 34), fill=INK if active else GRAY)
        if active:
            rule(d, 1240, y + 44, 1640, BLUE, 3)
    return img


def s6(t: float, dur: float) -> Image.Image:
    img = cream_bg().copy()
    d = ImageDraw.Draw(img)
    kicker(d, (120, 100), "long runs")
    d.text((120, 150), "checkpoint,", font=F(SANS_B, 92), fill=INK)
    d.text((120, 250), "don't compact truth.", font=F(SANS_B, 92), fill=INK)

    bx0, bx1, by = 120, 860, 450
    pct = 0.675 * ease(t / 1.4)
    d.rounded_rectangle((bx0, by, bx1, by + 28), radius=14, fill=(228, 224, 216))
    col = ORANGE if pct > 0.65 else YELLOW if pct > 0.4 else GREEN
    d.rounded_rectangle((bx0, by, bx0 + max(28, (bx1 - bx0) * pct), by + 28), radius=14, fill=col)
    d.text((bx0, by + 46), f"{pct * 100:.1f}%  ·  red  ·  checkpoint now", font=F(MONO, 22), fill=INK)

    box = (980, 150, 1800, 760)
    card(img, box)
    d.text((box[0] + 44, box[1] + 36), "# Checkpoint 2", font=F(MONO_B, 24), fill=INK)
    rows = [
        ("Mission", "rate limiting"),
        ("Occupancy", "2.7M / 4M"),
        ("Decisions", "D1, D2"),
        ("Invariants", "INV-1, INV-2"),
        ("Evidence", "middleware.py:14"),
        ("Next", "gateway/headers.py"),
    ]
    y = box[1] + 100
    for i, (key, val) in enumerate(rows):
        k = appear(t, 0.8 + i * 0.35)
        if k <= 0:
            break
        d.text((box[0] + 44, y), key, font=F(MONO_B, 22), fill=lerp(CREAM, MUTED, k))
        d.text((box[0] + 44, y + 30), val, font=F(MONO, 26), fill=lerp(CREAM, INK, k))
        y += 76
    if t > 3.6:
        k = appear(t, 3.6)
        d.rounded_rectangle((box[0] + 44, box[3] - 90, box[0] + 240, box[3] - 34), radius=28, outline=lerp(CREAM, GREEN, k), width=3)
        d.text((box[0] + 80, box[3] - 76), "PASS", font=F(MONO_B, 26), fill=lerp(CREAM, GREEN, k))
    return img


def s7(t: float, dur: float) -> Image.Image:
    img = cream_bg().copy()
    d = ImageDraw.Draw(img)
    kicker(d, (120, 100), "measured  ·  781k-token repo")
    d.text((120, 150), "what each strategy", font=F(SANS_B, 88), fill=INK)
    d.text((120, 250), "can even see", font=F(SANS_B, 88), fill=INK)

    rows = [
        ("rag-topk", 0.018, "1 file of 168", ORANGE),
        ("200k window", 0.256, "137 files", GRAY),
        ("resident · 4M", 1.0, "168 files", BLUE),
    ]
    x0, x1 = 520, 1500
    for i, (label, val, note, col) in enumerate(rows):
        y = 470 + i * 130
        d.text((120, y), label, font=F(MONO_B, 28), fill=INK)
        d.rounded_rectangle((x0, y, x1, y + 40), radius=20, fill=(228, 224, 216))
        w = (x1 - x0) * val * ease((t - 0.8 - i * 0.4) / 1.0)
        if w > 0:
            d.rounded_rectangle((x0, y, x0 + max(12, w), y + 40), radius=20, fill=col)
        d.text((x1 + 24, y), f"{val * 100:.1f}%", font=F(MONO_B, 30), fill=col)
        d.text((x0 + 20, y + 50), note, font=F(MONO, 20), fill=MUTED)
    k = appear(t, 4.6)
    if k > 0:
        d.text(
            (120, 850),
            "recorded run: 156/168 files read in full  ·  87 line citations  ·  0 invalid",
            font=F(MONO, 22),
            fill=lerp(CREAM, MUTED, k),
        )
        d.text((120, 905), "coverage is the ceiling on correctness, not correctness.", font=F(MONO, 22), fill=lerp(CREAM, MUTED, k))
    return img


def s8(t: float, dur: float) -> Image.Image:
    img = dark_bg().copy()
    d = ImageDraw.Draw(img)
    subq_mark(img, 120, 110, 72, appear(t, 0.1, 0.5))
    d.text((214, 118), "SubQ", font=F(SANS_B, 52), fill=CREAM)
    clip_line(img, (108, 280), "resident", F(SANS_B, 200), CREAM, appear(t, 0.2, 0.7), rise=90)

    k = appear(t, 0.9)
    if k > 0:
        end = oc_chip(img, 120, 560, k)
        d.text((end + 30, 578), "×  SubQ Savant", font=F(MONO, 26), fill=lerp(DARK, GRAY, k))

    k2 = appear(t, 1.6)
    if k2 > 0:
        d.text((120, 700), "stop retrieving. start residing.", font=F(MONO, 40), fill=lerp(DARK, ORANGE, k2))
    k3 = appear(t, 2.4)
    if k3 > 0:
        d.text((120, 800), REPO_URL, font=F(MONO, 34), fill=lerp(DARK, CREAM, k3))
        d.text((120, 860), "#BuiltWithSavant  #contest  @subquadratic", font=F(MONO, 22), fill=lerp(DARK, GRAY, k3))
    return img


@dataclass
class Scene:
    id: str
    text: str
    min_dur: float
    render: object
    dark: bool


SCENES = [
    Scene("01 / window", "Every model brags about its context window. SubQ built one that changes what you can actually put in it: four million tokens, in a single request.", 9.0, s1, True),
    Scene("02 / scale", "Four million tokens is not a bigger prompt. It is a whole repository, a full agent run, years of filings -- held at once, at the price of a small model.", 10.0, s2, False),
    Scene("03 / problem", "The old workflow still rations it: retrieve a few chunks, summarize, forget. Top-k retrieval shows an agent less than two percent of a real repository.", 10.0, s3, True),
    Scene("04 / product", "Resident is the workflow that spends the window instead of rationing it. Load the whole artifact. Map it. Number its invariants. Keep the source.", 11.0, s4, False),
    Scene("05 / loop", "Size the repo. Load it once. Map the modules and the invariants. Then edit in small batches and verify against the whole -- never against the diff alone.", 11.0, s5, False),
    Scene("06 / checkpoint", "When the run gets long, you don't compact the truth away. You checkpoint -- mission, decisions, invariants, evidence, one next action -- and resume without the transcript.", 11.0, s6, False),
    Scene("07 / proof", "On a real seven-hundred-eighty-one-thousand-token repo, retrieval sees one point eight percent. A two-hundred-kay window sees a quarter. Savant sees all of it. A recorded run read a hundred and fifty-six files in full and checked eighty-seven line-anchored citations -- zero invalid.", 11.0, s7, False),
    Scene("08 / close", "SubQ gave agents a four-million-token memory. Resident is how you use it. Stop retrieving. Start residing.", 10.0, s8, True),
]


# --------------------------------------------------------------------------- audio


def media_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)]
    )
    return float(out.strip())


def synth(tts_bin: str, voice: str, idx: int, text: str, out: Path) -> Path:
    key = hashlib.sha1((voice + text).encode()).hexdigest()[:10]
    mp3 = out / f"{idx:02d}-{key}.mp3"
    if mp3.exists() and mp3.stat().st_size > 0:
        return mp3
    last = ""
    for attempt in range(3):
        proc = subprocess.run(
            [tts_bin, "--voice", voice, "--text", text, "--write-media", str(mp3)],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0 and mp3.exists() and mp3.stat().st_size > 0:
            return mp3
        last = (proc.stderr or proc.stdout or "").strip()[-300:]
        if mp3.exists():
            mp3.unlink()
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"TTS failed: {last}")


def build_mix(mp3s: list[Path], starts: list[float], total: float, out_wav: Path, sr: int = 24000) -> None:
    n = int(total * sr) + sr // 2
    buf = array.array("h", [0]) * n
    for mp3, start in zip(mp3s, starts):
        raw = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", str(mp3), "-f", "s16le", "-ac", "1", "-ar", str(sr), "-"]
        )
        samples = array.array("h")
        samples.frombytes(raw)
        off = int((start + 0.35) * sr)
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


# --------------------------------------------------------------------------- main


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="/data/workspace/resident-brand-film.mp4")
    p.add_argument("--stills-dir", default="")
    p.add_argument("--no-tts", action="store_true")
    p.add_argument("--voice", default="en-US-AndrewNeural")
    p.add_argument("--tts-bin", default="edge-tts")
    p.add_argument("--audio-dir", default=str(HERE / "audio-brand"))
    p.add_argument("--fps", type=int, default=FPS)
    p.add_argument("--height", type=int, default=H, help="output height (width follows 16:9)")
    p.add_argument("--preset", default="superfast", help="x264 preset (ultrafast uses the least memory)")
    args = p.parse_args()

    out_h = args.height
    out_w = int(W * out_h / H)

    audio_dir = Path(args.audio_dir)
    audio_dir.mkdir(parents=True, exist_ok=True)

    durations: list[float] = []
    mp3s: list[Path] = []
    if args.no_tts:
        durations = [s.min_dur for s in SCENES]
    else:
        for i, scene in enumerate(SCENES, 1):
            mp3 = synth(args.tts_bin, args.voice, i, scene.text, audio_dir)
            mp3s.append(mp3)
            durations.append(max(scene.min_dur, media_duration(mp3) + 0.9))

    starts = [sum(durations[:i]) for i in range(len(durations))]
    total = sum(durations)
    print(f"scenes: {len(SCENES)}  total: {total:.1f}s", file=sys.stderr)
    for s, dur, start in zip(SCENES, durations, starts):
        print(f"  {start:6.1f}s  {dur:5.1f}s  {s.id}", file=sys.stderr)

    def push(img: Image.Image, local: float, dur: float) -> Image.Image:
        """Slow 2.5% push-in over the scene -- the cheapest cinematic tell there is."""
        z = 1.0 + 0.025 * min(1.0, local / max(0.1, dur))
        if z <= 1.0001:
            return img
        zw, zh = int(W * z), int(H * z)
        big = img.resize((zw, zh), Image.BILINEAR)
        x0, y0 = (zw - W) // 2, (zh - H) // 2
        return big.crop((x0, y0, x0 + W, y0 + H))

    xfade = 0.35

    def render_at(t: float) -> Image.Image:
        idx = 0
        for i, start in enumerate(starts):
            if t >= start:
                idx = i
        local = t - starts[idx]
        dur = durations[idx]
        scene = SCENES[idx]
        bg = dark_bg() if scene.dark else cream_bg()
        img = scene.render(local, dur)

        if idx == 0:
            img = Image.blend(bg, img, ease(local / 0.6))
        elif local < xfade:
            if SCENES[idx - 1].dark == scene.dark:
                prev = SCENES[idx - 1].render(durations[idx - 1] - 0.02, durations[idx - 1])
                img = Image.blend(prev, img, ease(local / xfade))
            else:
                img = Image.blend(bg, img, ease(local / xfade))
        if idx == len(SCENES) - 1 and local > dur - 0.6:
            img = Image.blend(bg, img, ease(max(0.0, (dur - local) / 0.6)))

        img = push(img, local, dur)
        d = ImageDraw.Draw(img)
        d.text((W - 260, 54), scene.id.upper(), font=F(MONO, 16), fill=MUTED if not scene.dark else GRAY)
        d.line([(0, H - 3), (int(W * (t / total)), H - 3)], fill=INK if not scene.dark else CREAM, width=3)
        cap = textwrap.wrap(scene.text, width=126)[:2]
        for j, line in enumerate(cap):
            d.text((120, 986 + j * 26), line, font=F(MONO, 19), fill=MUTED if not scene.dark else GRAY)
        return img

    if args.stills_dir:
        out = Path(args.stills_dir)
        out.mkdir(parents=True, exist_ok=True)
        for i, (start, dur) in enumerate(zip(starts, durations)):
            render_at(start + dur * 0.55).save(out / f"film-{i + 1:02d}.png")

    mix_wav = audio_dir / "mix.wav"
    audio_input: list[str] = []
    if not args.no_tts:
        build_mix(mp3s, starts, total, mix_wav)
        audio_input = ["-i", str(mix_wav)]

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{out_w}x{out_h}", "-r", str(args.fps), "-i", "-",
        *audio_input,
        "-c:v", "libx264", "-preset", args.preset, "-threads", "1", "-crf", "20",
        "-x264-params", "ref=1:bframes=0:rc-lookahead=10", "-pix_fmt", "yuv420p",
    ]
    if audio_input:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += ["-movflags", "+faststart", args.out]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    frames = int(round(total * args.fps))
    for i in range(frames):
        frame = render_at(i / args.fps)
        if out_h != H:
            frame = frame.resize((out_w, out_h), Image.BILINEAR)
        try:
            proc.stdin.write(frame.tobytes())
        except BrokenPipeError:
            print("ffmpeg closed the pipe early", file=sys.stderr)
            break
        if i % 300 == 0:
            print(f"frame {i}/{frames}", file=sys.stderr)
    proc.stdin.close()
    code = proc.wait()
    if code == 0:
        print(f"wrote {args.out} ({total:.1f}s, {out_w}x{out_h}, {args.fps}fps)")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
