#!/usr/bin/env python3
"""Render the Resident demo: an 80-second product reveal with voice-over.

Pipeline: edge-tts narration -> measured scene timings -> Pillow frames -> ffmpeg
(H.264 + AAC). Everything on screen comes from this repo's real output.

Usage:
  python3 demo/render_demo.py --out /data/workspace/resident-demo.mp4
  python3 demo/render_demo.py --out ... --no-tts            # silent preview
  python3 demo/render_demo.py --out ... --stills-dir /data/workspace/demo-stills

Requires: Pillow, ffmpeg, ffprobe. Voice needs `pip install edge-tts` (or --tts-bin).
Set REPO_URL before the final cut.
"""

from __future__ import annotations

import argparse
import array
import hashlib
import math
import shutil
import subprocess
import sys
import textwrap
import time
import wave
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 30
M = 140
REPO_URL = "github.com/tejas0111/resident"

BG = (11, 14, 20)
BG2 = (14, 20, 32)
PANEL = (17, 22, 31)
STROKE = (40, 48, 62)
GRID = (22, 28, 40)
TEXT = (230, 234, 242)
DIM = (139, 149, 167)
ACCENT = (91, 141, 239)
GREEN = (63, 185, 80)
AMBER = (210, 153, 34)
RED = (248, 81, 73)

MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

_fonts: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    key = (path, size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(path, size)
    return _fonts[key]


def lerp(a, b, k: float):
    k = max(0.0, min(1.0, k))
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


def ease(k: float) -> float:
    k = max(0.0, min(1.0, k))
    return 1 - (1 - k) ** 3


def appear(t: float, delay: float, dur: float = 0.45) -> float:
    return ease((t - delay) / dur)


def fade(color, k: float):
    return lerp(BG, color, max(0.0, min(1.0, k)))


def background() -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for y in range(H):
        d.line([(0, y), (W, y)], fill=lerp(BG, BG2, y / H))
    for x in range(0, W, 80):
        d.line([(x, 0), (x, H)], fill=GRID)
    for y in range(0, H, 80):
        d.line([(0, y), (W, y)], fill=GRID)
    return img


BASE = background()


# --------------------------------------------------------------------------- chrome


def chrome(d: ImageDraw.ImageDraw, t: float, total: float, label: str) -> None:
    d.text((M, 52), "resident", font=font(MONO_BOLD, 22), fill=TEXT)
    d.text((M, 82), label, font=font(MONO, 16), fill=DIM)
    right = "SubQ Savant  ·  4M-token window"
    d.text((W - M - d.textlength(right, font=font(MONO, 16)), 56), right, font=font(MONO, 16), fill=DIM)
    d.line([(0, H - 3), (int(W * (t / total)), H - 3)], fill=ACCENT, width=3)


def caption(d: ImageDraw.ImageDraw, text: str) -> None:
    lines = textwrap.wrap(text, width=122)[:3]
    y = 952
    for line in lines:
        d.text((M, y), line, font=font(MONO, 21), fill=DIM)
        y += 28


def panel(d: ImageDraw.ImageDraw, box, title: str) -> None:
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=16, fill=PANEL, outline=STROKE, width=2)
    d.text((x0 + 26, y0 + 16), title, font=font(MONO, 18), fill=DIM)
    d.line([(x0, y0 + 52), (x1, y0 + 52)], fill=STROKE, width=2)


# --------------------------------------------------------------------------- scenes


def s1_hook(d: ImageDraw.ImageDraw, t: float, dur: float) -> None:
    k = appear(t, 0.1)
    d.text((M, 210), "1.8%", font=font(MONO_BOLD, 230), fill=fade(RED, k))
    d.text((M + 12, 500), "of a real repository", font=font(SANS, 54), fill=fade(TEXT, appear(t, 0.6)))
    d.text((M + 12, 570), "reaches a top-k retriever", font=font(SANS, 54), fill=fade(TEXT, appear(t, 0.9)))

    track = (M + 12, 690, M + 912, 708)
    d.rounded_rectangle(track, radius=9, outline=STROKE, width=2)
    fill_w = 900 * 0.018 * ease((t - 1.4) / 1.2)
    if fill_w > 0:
        d.rounded_rectangle((track[0], track[1], track[0] + max(6, fill_w), track[3]), radius=9, fill=RED)
    d.text((M + 930, 680), "1 file of 168", font=font(MONO, 22), fill=fade(DIM, appear(t, 1.8)))

    if t > 3.2:
        d.text((M, 800), "the window was never the problem.", font=font(MONO, 38), fill=fade(DIM, appear(t, 3.2)))
    if t > 4.4:
        d.text((M, 860), "the workflow is.", font=font(MONO_BOLD, 38), fill=fade(ACCENT, appear(t, 4.4)))


def s2_problem(d: ImageDraw.ImageDraw, t: float, dur: float) -> None:
    d.text((M, 170), "168 files", font=font(MONO_BOLD, 26), fill=TEXT)
    d.text((M + 180, 174), "-- retrieval returns one", font=font(MONO, 20), fill=DIM)

    cols, rows = 24, 7
    x0, y0, cw, ch, gap = M, 230, 18, 12, 10
    for i in range(cols * rows):
        r, c = divmod(i, cols)
        x, y = x0 + c * (cw + gap), y0 + r * (ch + gap)
        hot = i == 96
        if hot and t < 1.2:
            continue
        d.rounded_rectangle((x, y, x + cw, y + ch), radius=2, fill=RED if hot else (34, 41, 54))

    items = [
        "the caller you didn't retrieve",
        "the migration that still uses the old key",
        "the invariant that lives between three files",
    ]
    for i, item in enumerate(items):
        k = appear(t, 2.0 + i * 1.6)
        if k <= 0:
            continue
        y = 300 + i * 96
        d.text((900, y), "x", font=font(MONO_BOLD, 34), fill=fade(RED, k))
        d.text((940, y + 2), item, font=font(MONO, 30), fill=fade(TEXT, k))

    if t > 7.0:
        d.text((M, 760), "you can't cite what you never saw.", font=font(SANS_BOLD, 62), fill=fade(TEXT, appear(t, 7.0)))


def s3_reveal(d: ImageDraw.ImageDraw, t: float, dur: float) -> None:
    k = appear(t, 0.1, 0.6)
    d.text((M, 300), "resident", font=font(SANS_BOLD, 170), fill=fade(TEXT, k))
    cw = d.textlength("resident", font=font(SANS_BOLD, 170))
    if int(t * 2) % 2 == 0 or t < 1.2:
        d.rectangle((M + cw + 16, 320, M + cw + 72, 450), fill=fade(ACCENT, k))
    d.text((M + 6, 540), "whole-repo workflow for long-context agents", font=font(SANS, 44), fill=fade(DIM, appear(t, 0.8)))

    y = 720
    d.rounded_rectangle((M, y, W - M, y + 22), radius=11, outline=STROKE, width=2)
    fill = (W - 2 * M) * ease((t - 1.6) / 2.0)
    if fill > 0:
        d.rounded_rectangle((M, y, M + max(10, fill), y + 22), radius=11, fill=ACCENT)
    d.text((M, y + 44), "4,000,000 tokens", font=font(MONO_BOLD, 26), fill=TEXT)
    d.text((W - M - d.textlength("one request", font=font(MONO, 22)), y + 46), "one request", font=font(MONO, 22), fill=DIM)

    for i, chip in enumerate(["skill", "CLI", "checkpoints"]):
        kk = appear(t, 3.0 + i * 0.3)
        if kk <= 0:
            continue
        x = M + i * 230
        d.rounded_rectangle((x, 860, x + 200, 916), radius=28, outline=fade(STROKE, kk), width=2)
        d.text((x + 44, 876), chip, font=font(MONO, 22), fill=fade(DIM, kk))


def s4_how(d: ImageDraw.ImageDraw, t: float, dur: float) -> None:
    panel(d, (100, 170, 1240, 730), "terminal")
    mono = font(MONO, 27)
    lines = [
        ("$ resident.py manifest ~/repo --window 4000000", TEXT, 0.3),
        ("168 files   ~781.3k tokens", DIM, 1.4),
        ("19.5% of 4M   [Green]", GREEN, 2.0),
        ("$ resident.py pack ~/repo --task \"map every auth path\"", TEXT, 3.0),
        ("packed 168 files -> prompt.md", GREEN, 4.6),
        ("one request. no chunks.", ACCENT, 5.4),
    ]
    y = 260
    for text, color, delay in lines:
        if t < delay:
            break
        d.text((150, y), text, font=mono, fill=color)
        y += 66 if text.startswith("$") else 52

    steps = ["size", "ingest", "map", "plan", "act", "verify", "checkpoint"]
    current = min(len(steps) - 1, int(max(0, t - 0.5) / 1.5))
    for i, step in enumerate(steps):
        y = 220 + i * 74
        active = i == current
        color = ACCENT if active else DIM
        d.text((1330, y), f"0{i + 1}", font=font(MONO, 20), fill=color)
        d.text((1380, y - 8), step, font=font(MONO_BOLD if active else MONO, 32), fill=color)
        if active:
            d.rectangle((1330, y + 40, 1690, y + 42), fill=ACCENT)

    d.text((100, 800), "load once. keep it. never edit from a summary.", font=font(MONO, 28), fill=fade(DIM, appear(t, 6.0)))


def s5_checkpoint(d: ImageDraw.ImageDraw, t: float, dur: float) -> None:
    d.text((M, 170), "the run gets long", font=font(SANS_BOLD, 52), fill=TEXT)
    d.text((M, 240), "zone policy", font=font(MONO, 22), fill=DIM)

    bx0, bx1, by = M, M + 760, 330
    pct = 0.675 * ease((t - 0.6) / 1.4)
    d.rounded_rectangle((bx0, by, bx1, by + 34), radius=17, fill=(30, 36, 48))
    for edge in (0.40, 0.65, 0.85):
        x = bx0 + (bx1 - bx0) * edge
        d.line([(x, by - 8), (x, by + 42)], fill=(60, 68, 84), width=2)
    color = GREEN if pct < 0.4 else AMBER if pct < 0.65 else RED
    d.rounded_rectangle((bx0, by, bx0 + max(34, (bx1 - bx0) * pct), by + 34), radius=17, fill=color)
    d.text((bx0, by + 56), "green", font=font(MONO, 17), fill=DIM)
    d.text((bx0 + (bx1 - bx0) * 0.40 + 4, by + 56), "amber", font=font(MONO, 17), fill=DIM)
    d.text((bx0 + (bx1 - bx0) * 0.65 + 4, by + 56), "red", font=font(MONO, 17), fill=DIM)
    d.text((bx1 - 130, by - 50), f"{pct * 100:.1f}%", font=font(MONO_BOLD, 30), fill=color)
    if t > 2.2:
        d.text((M, by + 120), "checkpoint now.", font=font(MONO_BOLD, 40), fill=fade(RED, appear(t, 2.2)))
        d.text((M, by + 180), "evict noise, never truth.", font=font(MONO, 26), fill=fade(DIM, appear(t, 2.6)))

    # checkpoint card
    card = (1010, 170, 1780, 760)
    d.rounded_rectangle(card, radius=18, fill=PANEL, outline=STROKE, width=2)
    d.text((1050, 200), "# Checkpoint 2", font=font(MONO_BOLD, 24), fill=TEXT)
    rows = [
        ("Mission:", "rate limiting"),
        ("Occupancy:", "2.7M / 4M"),
        ("Decisions:", "D1, D2"),
        ("Invariants:", "INV-1, INV-2"),
        ("Evidence:", "middleware.py:14"),
        ("Next:", "gateway/headers.py"),
    ]
    y = 270
    for i, (key, val) in enumerate(rows):
        k = appear(t, 1.0 + i * 0.45)
        if k <= 0:
            break
        d.text((1050, y), key, font=font(MONO_BOLD, 24), fill=fade(DIM, k))
        d.text((1050, y + 32), val, font=font(MONO, 26), fill=fade(TEXT, k))
        y += 78

    if t > 4.2:
        k = appear(t, 4.2)
        d.rounded_rectangle((1050, 660, 1240, 716), radius=28, outline=fade(GREEN, k), width=3)
        d.text((1084, 674), "PASS", font=font(MONO_BOLD, 26), fill=fade(GREEN, k))


def s6_coverage(d: ImageDraw.ImageDraw, t: float, dur: float) -> None:
    d.text((M, 150), "what each strategy can even see", font=font(SANS_BOLD, 58), fill=TEXT)
    d.text((M + 2, 226), "781k-token repo  ·  same task  ·  share of tokens visible", font=font(MONO, 23), fill=DIM)

    rows = [
        ("rag-topk", 0.018, "1 file of 168", RED),
        ("resident-200k", 0.256, "137 files", AMBER),
        ("resident · 4M", 1.0, "168 files", GREEN),
    ]
    x0, x1 = 520, 1600
    for i, (label, value, note, color) in enumerate(rows):
        y = 360 + i * 160
        k = appear(t, 0.3 + i * 0.4, 0.5)
        if k <= 0:
            continue
        d.text((M, y), label, font=font(MONO_BOLD, 32), fill=fade(TEXT, k))
        d.rounded_rectangle((x0, y, x1, y + 46), radius=23, fill=(28, 34, 45))
        w = (x1 - x0) * value * ease((t - 0.8 - i * 0.5) / 1.2)
        if w > 0:
            d.rounded_rectangle((x0, y, x0 + max(12, w), y + 46), radius=23, fill=color)
        d.text((x1 + 26, y + 4), f"{value * 100:.1f}%", font=font(MONO_BOLD, 34), fill=fade(color, k))
        d.text((x0 + 20, y + 58), note, font=font(MONO, 20), fill=fade(DIM, k))

    if t > 4.8:
        d.text((M, 880), "coverage is the ceiling on correctness, not correctness.", font=font(MONO, 24), fill=fade(DIM, appear(t, 4.8)))


def s7_edge(d: ImageDraw.ImageDraw, t: float, dur: float) -> None:
    d.text((M, 150), "why the window changes the workflow", font=font(SANS_BOLD, 56), fill=TEXT)

    d.rounded_rectangle((M, 280, 980, 400), radius=16, fill=PANEL, outline=STROKE, width=2)
    d.text((M + 30, 306), "one resident prefix", font=font(MONO_BOLD, 28), fill=TEXT)
    d.text((M + 30, 348), "cached across every fork", font=font(MONO, 21), fill=DIM)

    for i, name in enumerate(["verifier A", "verifier B", "verifier C"]):
        k = appear(t, 1.2 + i * 0.5)
        if k <= 0:
            continue
        x = M + i * 300
        y = 540
        d.line([(M + 420, 400), (x + 110, y)], fill=fade(STROKE, k), width=2)
        d.rounded_rectangle((x, y, x + 240, y + 96), radius=14, fill=PANEL, outline=fade(ACCENT, k), width=2)
        d.text((x + 34, y + 32), name, font=font(MONO, 24), fill=fade(TEXT, k))

    d.text((M, 740), "every check sees the whole repo.", font=font(MONO, 28), fill=fade(DIM, appear(t, 3.2)))

    x = 1120
    d.text((x, 300), "cost of one task", font=font(MONO, 22), fill=DIM)
    d.text((x, 350), "$0.20", font=font(MONO_BOLD, 56), fill=GREEN)
    d.text((x + 250, 362), "one full read", font=font(MONO, 24), fill=DIM)
    d.line([(x, 450), (1740, 450)], fill=STROKE, width=2)
    d.text((x, 490), "$0.40", font=font(MONO_BOLD, 56), fill=RED)
    d.text((x + 250, 502), "40 retrieval turns", font=font(MONO, 24), fill=DIM)
    d.text((x, 610), "and the retrieval still", font=font(MONO, 22), fill=DIM)
    d.text((x, 646), "missed the caller.", font=font(MONO, 22), fill=DIM)


def s8_close(d: ImageDraw.ImageDraw, t: float, dur: float) -> None:
    k = appear(t, 0.1, 0.6)
    d.text((M, 280), "resident", font=font(SANS_BOLD, 150), fill=fade(TEXT, k))
    d.text((M + 6, 470), "stop retrieving. start residing.", font=font(MONO, 36), fill=fade(ACCENT, appear(t, 0.8)))

    if t > 1.6:
        kk = appear(t, 1.6)
        d.text((M + 4, 600), REPO_URL, font=font(MONO, 40), fill=fade(TEXT, kk))

    if t > 2.4:
        kk = appear(t, 2.4)
        d.text((M + 4, 700), "#BuiltWithSavant   #contest   @subquadratic", font=font(MONO, 28), fill=fade(DIM, kk))

    if t > 3.0:
        kk = appear(t, 3.0)
        d.text((M + 4, 800), "MIT  ·  built with SubQ Savant", font=font(MONO, 22), fill=fade(DIM, kk))


@dataclass
class Scene:
    id: str
    text: str
    min_dur: float
    render: object


SCENES = [
    Scene("01 / issue", "Top-k retrieval shows your agent less than two percent of a real repository. The window was never the problem. The workflow is.", 7.0, s1_hook),
    Scene("02 / issue", "One file out of a hundred and sixty-eight. You can't cite what you never saw. The bug hides in the caller you didn't retrieve, the migration that still uses the old key, the invariant that lives between three files.", 9.0, s2_problem),
    Scene("03 / skill", "This is Resident. A whole-repo workflow built for SubQ Savant's four-million-token window.", 6.0, s3_reveal),
    Scene("04 / skill", "Size the repo. Load it once, in dependency order. Map the modules, number the invariants, and keep the source resident instead of summarizing it away.", 10.0, s4_how),
    Scene("05 / skill", "When the run gets long, you don't compact the truth away. You checkpoint: mission, decisions, invariants, evidence, and exactly one next action. A fresh agent resumes without the transcript.", 11.0, s5_checkpoint),
    Scene("06 / benefit", "On a real seven-hundred-eighty-one-thousand-token repo, retrieval sees one point eight percent. A two-hundred-kay window sees a quarter. Savant sees all of it.", 10.0, s6_coverage),
    Scene("07 / benefit", "And the workflow gets its edge from the window: verifier forks share one cached prefix. Every check sees the whole repo, and you pay for the context once, not forty times.", 10.0, s7_edge),
    Scene("08 / close", "Stop retrieving. Start residing. Resident is open source, built with SubQ Savant. Repo and demo in the post.", 6.0, s8_close),
]


# --------------------------------------------------------------------------- audio


def media_duration(path: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)]
    )
    return float(out.strip())


def synth(tts_bin: str, voice: str, scene: Scene, out: Path) -> Path:
    key = hashlib.sha1((voice + "\n" + scene.text).encode()).hexdigest()[:10]
    mp3 = out / f"{scene.id.split('/')[0].strip()}-{key}.mp3"
    if mp3.exists() and mp3.stat().st_size > 0:
        return mp3
    last = ""
    for attempt in range(3):
        proc = subprocess.run(
            [tts_bin, "--voice", voice, "--text", scene.text, "--write-media", str(mp3)],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0 and mp3.exists() and mp3.stat().st_size > 0:
            return mp3
        last = (proc.stderr or proc.stdout or "").strip()[-300:]
        if mp3.exists():
            mp3.unlink()
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"TTS failed for {scene.id}: {last}")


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
    p.add_argument("--out", default="resident-demo.mp4")
    p.add_argument("--stills-dir", default="")
    p.add_argument("--no-tts", action="store_true", help="silent preview using minimum durations")
    p.add_argument("--voice", default="en-US-AndrewNeural")
    p.add_argument("--tts-bin", default="edge-tts")
    p.add_argument("--audio-dir", default=str(Path(__file__).parent / "audio"))
    p.add_argument("--fps", type=int, default=FPS)
    args = p.parse_args()

    audio_dir = Path(args.audio_dir)
    audio_dir.mkdir(parents=True, exist_ok=True)

    durations: list[float] = []
    mp3s: list[Path] = []
    if args.no_tts:
        durations = [s.min_dur for s in SCENES]
    else:
        tts = shutil.which(args.tts_bin)
        if not tts:
            print(f"error: {args.tts_bin} not found. Install edge-tts or pass --tts-bin / --no-tts.", file=sys.stderr)
            return 2
        for scene in SCENES:
            mp3 = synth(tts, args.voice, scene, audio_dir)
            mp3s.append(mp3)
            voice_dur = media_duration(mp3)
            durations.append(max(scene.min_dur, voice_dur + 1.0))

    starts = [sum(durations[:i]) for i in range(len(durations))]
    total = sum(durations)
    print(f"scenes: {len(SCENES)}  total: {total:.1f}s", file=sys.stderr)
    for s, dur, start in zip(SCENES, durations, starts):
        print(f"  {start:6.1f}s  {dur:5.1f}s  {s.id}", file=sys.stderr)

    def render_at(t: float) -> Image.Image:
        idx = 0
        for i, start in enumerate(starts):
            if t >= start:
                idx = i
        local = t - starts[idx]
        dur = durations[idx]
        img = BASE.copy()
        d = ImageDraw.Draw(img)
        SCENES[idx].render(d, local, dur)
        a = min(1.0, local / 0.35, (dur - local) / 0.35)
        if a < 1.0:
            img = Image.blend(BASE, img, max(0.0, a))
            d = ImageDraw.Draw(img)
        chrome(d, t, total, SCENES[idx].id)
        caption(d, SCENES[idx].text)
        return img

    if args.stills_dir:
        out = Path(args.stills_dir)
        out.mkdir(parents=True, exist_ok=True)
        for i, (start, dur) in enumerate(zip(starts, durations)):
            render_at(start + dur * 0.6).save(out / f"scene-{i + 1:02d}.png")

    mix_wav = audio_dir / "mix.wav"
    if not args.no_tts:
        build_mix(mp3s, starts, total, mix_wav)
        audio_input = ["-i", str(mix_wav)]
    else:
        audio_input = []

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(args.fps), "-i", "-",
        *audio_input,
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
    ]
    if audio_input:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += ["-movflags", "+faststart", args.out]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    frames = int(round(total * args.fps))
    for i in range(frames):
        proc.stdin.write(render_at(i / args.fps).tobytes())
        if i % 300 == 0:
            print(f"frame {i}/{frames}", file=sys.stderr)
    proc.stdin.close()
    code = proc.wait()
    if code == 0:
        print(f"wrote {args.out} ({total:.1f}s, {W}x{H}, {args.fps}fps)")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
