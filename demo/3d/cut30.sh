#!/usr/bin/env bash
# 30-second X-length cut of the final film: intro -> workflow -> measurement -> result -> end card.
# Pairwise crossfades (0.5s); music-only bed so no narration is chopped mid-sentence.
set -euo pipefail
cd "$(dirname "$0")"

SRC=${SRC:-/data/workspace/resident-film-final.mp4}
OUT=${OUT:-/data/workspace/resident-film-30s.mp4}
STAGE="${OUT%.mp4}.staging.mp4"

# start|end pairs (seconds) into the final film
CLIPS=("0|8.0" "17.5|25.0" "32.5|39.5" "39.5|43.5" "55.5|61.0")

i=0
for spec in "${CLIPS[@]}"; do
  i=$((i + 1))
  IFS='|' read -r a b <<<"$spec"
  ffmpeg -y -hide_banner -loglevel error -ss "$a" -to "$b" -i "$SRC" \
    -an -vf scale=1280:720:flags=lanczos -r 24 -threads 1 -c:v libx264 -preset veryfast -crf 18 "/data/tmp/c30-$i.mp4"
done

dur() { ffprobe -v error -show_entries format=duration -of csv=p=0 "$1"; }

acc=/data/tmp/c30-1.mp4
running=$(dur "$acc")
for j in 2 3 4 5; do
  next=/data/tmp/c30-$j.mp4
  d=$(dur "$next")
  offset=$(awk -v r="$running" 'BEGIN{printf "%.3f", r - 0.5}')
  out=/data/tmp/c30-joined-$j.mp4
  ffmpeg -y -hide_banner -loglevel error -i "$acc" -i "$next" \
    -filter_complex "[0:v][1:v]xfade=transition=fade:duration=0.5:offset=${offset},format=yuv420p[x]" \
    -map "[x]" -r 24 -threads 1 -c:v libx264 -preset veryfast -crf 19 "$out"
  acc=$out
  running=$(awk -v r="$running" -v d="$d" 'BEGIN{printf "%.3f", r + d - 0.5}')
done

# music bed: the assembled score, first 30s, faded out
ffmpeg -y -hide_banner -loglevel error -i /data/tmp/film-score.wav \
  -af "atrim=0:30,afade=t=out:st=28:d=2" /data/tmp/c30-score.wav 2>/dev/null || true
if [ ! -s /data/tmp/c30-score.wav ]; then
  ffmpeg -y -hide_banner -loglevel error -i "$SRC" -vn -af "atrim=0:30,afade=t=out:st=28:d=2" /data/tmp/c30-score.wav
fi

ffmpeg -y -hide_banner -loglevel error -i "$acc" -i /data/tmp/c30-score.wav \
  -c:v copy -c:a aac -b:a 192k -shortest "$STAGE"
mv "$STAGE" "$OUT"
rm -f /data/tmp/c30-*.mp4
ffprobe -v error -show_entries format=duration,size -of default=nw=1 "$OUT"
echo "wrote $OUT"
