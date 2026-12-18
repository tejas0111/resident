#!/usr/bin/env bash
# Rebuild the full film from the 1080p 3D segments: intro/sting -> assembly -> narration.
# Safe to re-run: every stage writes atomically and the assembly is deterministic.
set -euo pipefail
cd "$(dirname "$0")"

bash make3d.sh
INTRO=/data/tmp/intro-3d.mp4 STING=/data/tmp/sting-3d.mp4 bash assemble.sh
PICTURE=/data/workspace/resident-film-full.mp4 OUT=/data/workspace/resident-film-final.mp4 bash narrate.sh

# shareable cuts
ffmpeg -y -hide_banner -loglevel error -i /data/workspace/resident-film-final.mp4 \
  -c:v libx264 -preset slow -crf 23 -c:a copy /data/workspace/resident-film-final-compressed.mp4
ffmpeg -y -hide_banner -loglevel error -i /data/workspace/resident-film-final.mp4 \
  -vf scale=1280:720:flags=lanczos -c:v libx264 -preset medium -crf 24 -c:a copy \
  /data/workspace/resident-film-final-720p.mp4

for f in /data/workspace/resident-film-final.mp4 /data/workspace/resident-film-final-compressed.mp4 \
         /data/workspace/resident-film-final-720p.mp4; do
  printf "%s " "$(basename "$f")"
  ffprobe -v error -show_entries format=duration,size -of default=nw=1 "$f" | tr '\n' ' '
  echo
done
