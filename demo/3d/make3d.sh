#!/usr/bin/env bash
# Rebuild the 1080p 3D intro and logo sting from the native-resolution frames.
# The frame set is two disjoint ranges (1-96 intro, 187-258 sting), so each range
# is interpolated separately before being cut.
set -euo pipefail
cd "$(dirname "$0")"

DIR=${DIR:-/data/workspace/resident-3d-frames1080}
LIFT="eq=gamma=1.35:brightness=0.03:saturation=1.05"

for f in 1 96 187 258; do
  [ -s "$DIR/f_$(printf '%04d' $f).jpg" ] || { echo "missing frame $f in $DIR" >&2; exit 1; }
done

# intro: frames 1-96 -> 8s at 24 fps
ffmpeg -y -hide_banner -loglevel error -framerate 12 -start_number 1 -i "$DIR/f_%04d.jpg" \
  -vf "minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:vsbmc=1,${LIFT}" \
  -r 24 -t 8 -c:v libx264 -preset fast -crf 16 /data/tmp/intro-3d.mp4

# sting: frames 187-258 -> interpolate to 24 fps, keep the first 6s
ffmpeg -y -hide_banner -loglevel error -framerate 12 -start_number 187 -i "$DIR/f_%04d.jpg" \
  -vf "minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:vsbmc=1,${LIFT}" \
  -r 24 -t 6 -c:v libx264 -preset fast -crf 16 /data/tmp/sting-3d.mp4

for f in /data/tmp/intro-3d.mp4 /data/tmp/sting-3d.mp4; do
  echo "$f: $(ffprobe -v error -select_streams v -show_entries stream=width,height -show_entries format=duration -of csv=p=0 "$f")"
done
