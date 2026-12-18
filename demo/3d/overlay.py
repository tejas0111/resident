#!/usr/bin/env python3
"""End-card typography for the 3D film, as a transparent 1920x1080 PNG.

The 3D scene renders the mark only; this overlay supplies the wordmark,
tagline and repo URL, composited during the final encode.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
CREAM = (237, 233, 222, 255)
MUTED = (158, 152, 140, 255)
ACCENT = (255, 226, 55, 255)

REPO_URL = "github.com/tejas0111/resident"

MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

x = 1104
title = ImageFont.truetype(MONO_B, 118)
tag = ImageFont.truetype(MONO, 33)
url = ImageFont.truetype(MONO, 27)
kicker = ImageFont.truetype(MONO, 22)

d.text((x, 400), "RESIDENT", font=title, fill=CREAM)
d.text((x + 4, 545), "whole-repo residency for", font=tag, fill=MUTED)
d.text((x + 4, 586), "long-context agents", font=tag, fill=MUTED)
d.text((x + 4, 660), "MIT  ·  built with SubQ Savant", font=url, fill=MUTED)
d.text((x + 4, 700), REPO_URL, font=url, fill=MUTED)

# small accent rule + kicker above the wordmark
d.rectangle((x + 4, 360, x + 74, 364), fill=ACCENT)
d.text((x + 4, 320), "SUBQ SAVANT / 4M CONTEXT", font=kicker, fill=MUTED)

out = Path(__file__).resolve().parent / "endcard.png"
out.parent.mkdir(parents=True, exist_ok=True)
img.save(out)
print(f"wrote {out}")
