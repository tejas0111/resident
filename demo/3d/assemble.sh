#!/usr/bin/env bash
# Assemble the full project film: 3D intro -> 2D scenes 1-7 -> 3D logo sting -> end card.
# Crossfades are applied pairwise (the 10-input xfade chain OOMs on this box).
set -euo pipefail
cd "$(dirname "$0")"

D=${D:-/data/workspace/film2d}
INTRO=${INTRO:-/data/tmp/intro-3d-5.mp4}
STING=${STING:-/data/tmp/sting-3d-4.mp4}
OUT=${OUT:-/data/workspace/resident-film-full.mp4}
STAGE="${OUT%.mp4}.staging.mp4"

SEGS=("$INTRO" "$D/seg-01.mp4" "$D/seg-02.mp4" "$D/seg-03.mp4" "$D/seg-04.mp4" "$D/seg-04b.mp4" \
      "$D/seg-05.mp4" "$D/seg-06.mp4" "$D/seg-06b.mp4" "$D/seg-07.mp4" "$D/seg-07b.mp4" "$STING" "$D/seg-08.mp4")
for f in "${SEGS[@]}"; do
  [ -s "$f" ] || { echo "missing segment: $f" >&2; exit 1; }
done

dur() { ffprobe -v error -show_entries format=duration -of csv=p=0 "$1"; }

# pairwise crossfade chain (resumable: completed joins are reused across restarts)
ACC_DIR=${ACC_DIR:-/data/workspace/resident-3d-acc}
mkdir -p "$ACC_DIR"
acc=${SEGS[0]}
running=$(dur "$acc")
i=0
for next in "${SEGS[@]:1}"; do
  i=$((i + 1))
  d=$(dur "$next")
  offset=$(awk -v r="$running" 'BEGIN{printf "%.3f", r - 0.5}')
  out=$ACC_DIR/acc-$i.mp4
  want=$(awk -v r="$running" -v d="$d" 'BEGIN{printf "%.3f", r + d - 0.5}')
  have=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$out" 2>/dev/null || echo 0)
  if awk -v h="$have" -v w="$want" 'BEGIN{exit !(h > w - 0.3 && h < w + 0.3)}'; then
    echo "reusing join $i ($have s)"
  else
    rm -f "$out"
    ffmpeg -y -hide_banner -loglevel error -i "$acc" -i "$next" \
      -filter_complex "[0:v][1:v]xfade=transition=fade:duration=0.5:offset=${offset}[x]" \
      -map "[x]" -r 24 -c:v libx264 -preset medium -crf 17 "$out"
  fi
  acc=$out
  running=$(awk -v r="$running" -v d="$d" 'BEGIN{printf "%.3f", r + d - 0.5}')
  echo "joined $(basename "$next") -> $running s"
done
cp "$acc" "$STAGE"

# score: ambient bed with swells at the measurement and the sting
DUR=$(awk -v r="$running" 'BEGIN{printf "%d", r}')
ffmpeg -y -hide_banner -loglevel error \
  -f lavfi -i "aevalsrc=0.10*sin(2*PI*55*t)+0.06*sin(2*PI*82.5*t)+0.04*sin(2*PI*110*t)*(0.5+0.5*sin(2*PI*0.05*t)):s=44100:d=${DUR}" \
  -f lavfi -i "aevalsrc=0.035*sin(2*PI*220*t)*(0.5+0.5*sin(2*PI*0.11*t))+0.02*sin(2*PI*330*t)*(0.5+0.5*sin(2*PI*0.07*t)):s=44100:d=${DUR}" \
  -f lavfi -i "anoisesrc=color=brown:amplitude=0.05:d=${DUR}:s=44100" \
  -f lavfi -i "aevalsrc=0.05*sin(2*PI*60*mod(t\,0.75)):s=44100:d=${DUR}" \
  -filter_complex "\
[0:a]volume='0.5+0.25*between(t,26,40)+0.25*between(t,49,57)':eval=frame[d];\
[1:a]lowpass=f=900,volume='0.45+0.3*between(t,26,40)':eval=frame[s];\
[2:a]lowpass=f=380,volume=0.4[n];\
[3:a]lowpass=f=180,volume=0.22[p];\
[d][s][n][p]amix=inputs=4:duration=longest,aecho=0.8:0.6:60|140:0.25|0.15,volume=9,\
afade=t=in:d=1.5,afade=t=out:st=$((DUR-2)):d=2[a]" \
  -map "[a]" -t "$DUR" -c:a pcm_s16le /data/tmp/film-score.wav

ffmpeg -y -hide_banner -loglevel error -i "$STAGE" -i /data/tmp/film-score.wav \
  -c:v copy -c:a aac -b:a 192k -shortest "$OUT.tmp.mp4"
mv "$OUT.tmp.mp4" "$OUT"
rm -f "$ACC_DIR"/acc-*.mp4 "$STAGE"
ffprobe -v error -show_entries format=duration,size -of default=nw=1 "$OUT"
echo "wrote $OUT"
