# 3D film pipeline

A fully procedural 3D brand film: the SubQ mark as five glossy monoliths in a
low-key studio, rendered with Blender/Cycles, finished with ffmpeg.

| File | Role |
| --- | --- |
| `film.py` | Blender scene: geometry, brand materials, lights, four-shot camera move. Renders stills or frame ranges. |
| `overlay.py` | Generates the end-card typography (`endcard.png`) with Pillow. |
| `finish.sh` | Upscale, 12 -> 24 fps interpolation, overlay composite, grade, grain, synthesized ambient score, mux. |

## Requirements

- Blender 4.3+ (`blender` on PATH)
- Python 3 with Pillow
- ffmpeg with libx264

## Usage

```bash
# 1. render frames (JPEG) from the Blender scene
blender -b --factory-startup -P film.py -- --frames 1 264 --outdir /tmp/frames --samples 16 --percent 50

# 2. typography overlay
python3 overlay.py

# 3. finish: 1080p24 cut with score
FRAMES=/tmp/frames OUT=resident-3d.mp4 ./finish.sh
```

Render cost scales with resolution and samples; the reference render used
960x540 at 16 samples (no denoiser is available in the stock Debian Blender
build, so grain is added in post instead).

The repo URL in `overlay.py` is rewritten by `make set-repo-url URL=...`.
