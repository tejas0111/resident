# Demo videos

Three reproducible cuts, all rendered from code, all using real output from this repo.

| Cut | Script | Length | What it is |
| --- | --- | --- | --- |
| **Brand film** (primary) | `brand_film.py` | 91.5s | Product intro in the SubQ palette: window -> scale -> problem -> product -> loop -> checkpoint -> proof -> close |
| Brand film, cinematic 720p | `brand_film.py --height 720 --preset ultrafast` | 91.6s | Same film with the slow push-ins and dissolves. Encoded at 720p because 1080p x264 was OOM-killed in this sandbox three times. |
| Workflow cut | `render_demo.py` | 83.0s | Terminal-led walkthrough of the workflow |
| Style lab | `style_lab.py` | 10 x 5s | Ten alternative design directions, same content and voice |

Rendered output (not committed):

```
/data/workspace/resident-brand-film.mp4       1080p, no camera moves (fallback)
/data/workspace/resident-brand-film-720p.mp4  720p, cinematic push-in + dissolves
/data/workspace/resident-demo.mp4
/data/workspace/demo-samples/sampler.mp4
```

## Brand film

Swiss editorial layout with brutalist scale, the official SubQ palette and mark,
mask reveals instead of generic fades, and a voice-over with on-screen captions.

| Time | Scene |
| --- | --- |
| 0:00 | SubQ mark, `4M`, "tokens. one request." |
| 0:09 | What 4M holds: a repo, a run, filings |
| 0:20 | The problem: 1.8% of a repo reaches retrieval |
| 0:30 | Resident: load, map, verify |
| 0:41 | The loop, in a refined terminal |
| 0:52 | Checkpoint at Red; PASS |
| 1:04 | Coverage: 1.8% / 25.6% / 100% |
| 1:14 | Close: SubQ x OpenCode x Resident |

```bash
python3 demo/brand_film.py \
  --tts-bin /path/to/edge-tts \
  --out /data/workspace/resident-brand-film.mp4 \
  --stills-dir /data/workspace/brand-film-stills
```

Set the URL with `make set-repo-url URL=https://github.com/tejas0111/resident` (it rewrites
`REPO_URL` in every renderer) before the final cut.

## Workflow cut

Terminal-style, 83s, scene-by-scene: issue -> skill -> benefit -> close. See the
scene table in [`../docs/SUBMISSION.md`](../docs/SUBMISSION.md).

```bash
python3 demo/render_demo.py --tts-bin /path/to/edge-tts --out /data/workspace/resident-demo.mp4
```

## Style lab

Ten 5-second samples, same words and same voice line, ten different design systems.
Use it to choose a direction before committing to a full cut.

```bash
python3 demo/style_lab.py --tts-bin /path/to/edge-tts --out-dir /data/workspace/demo-samples
```

## Requirements

Pillow, ffmpeg, ffprobe, and edge-tts for the voice. Audio clips and mixes are cached in
`demo/audio*/` (git-ignored).

## Assets

`assets/subq-mark.svg` is Subquadratic's mark, from subq.ai/favicon.svg, used to draw the
brand mark. `assets/opencode-favicon.png` is OpenCode's favicon from opencode.ai, used in
the co-brand lockup. Both are the respective owners' marks, used here to refer to them.
