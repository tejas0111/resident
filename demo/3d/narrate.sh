#!/usr/bin/env bash
# Narration + final mix. Each line is synthesized, time-placed at its scene start,
# and ducked under the ambient score. Takes the assembled film and replaces its audio.
set -euo pipefail
cd "$(dirname "$0")"

TTS=${TTS:-/data/workspace/tts-venv/bin/edge-tts}
VOICE=${VOICE:-en-US-AvaNeural}
PICTURE=${PICTURE:-/data/workspace/resident-film-full.mp4}
OUT=${OUT:-/data/workspace/resident-film-final.mp4}
TMP=/data/tmp/narr
mkdir -p "$TMP"

# start_s | max_s | text
LINES=(
  "0.6|4.2|Your agent can read four million tokens. So why is it still grepping?"
  "4.7|4.4|Because retrieval decides what it never sees."
  "9.2|5.4|Resident is a whole-repo workflow, built for SubQ Savant."
  "14.7|7.4|Five moves: size, map, pack into one request, checkpoint before compaction, verify. The repo stays resident the whole time."
  "22.2|7.4|That one request carries the whole repo: a hundred sixty-eight files, seven hundred eighty-one thousand tokens."
  "29.7|7.4|A stdlib CLI does the work: pack, check the checkpoint contract, and ground every citation."
  "37.2|6.4|Retrieval shows the model under two percent. Savant's four-million window holds all of it."
  "43.7|6.4|Sealed-key calibration, then a pre-registered run: thirteen of fourteen facts, each with a grounded quote."
  "50.2|7.4|On the real FHEVM repo: a hundred fifty-six of a hundred sixty-eight files, and every line citation valid."
  "57.7|4.4|It runs in OpenCode, as three commands."
  "62.2|5.4|Honest limits: one repo, one key, one scorer -- so the protocol ships with the code."
  "67.7|3.4|Built with Savant. Four million tokens, actually used."
  "71.2|5.0|Resident. MIT licensed. Make your agent read before it writes."
)

inputs=()
filters=""
labels=""
TIMELINE=${TIMELINE:-/data/workspace/film-timeline.txt}
if [ -s "$TIMELINE" ]; then
  # one narration line per assembled segment, in order: slot = segment start + 0.5s
  mapfile -t SEGROWS < "$TIMELINE"
  NEW=()
  for idx in "${!LINES[@]}"; do
    IFS='|' read -r _ _ text <<<"${LINES[$idx]}"
    if [ "$idx" -eq 0 ]; then
      s0=0; s1=$(awk '{print $2}' <<<"${SEGROWS[0]}")
    else
      read -r _ s0 s1 <<<"${SEGROWS[$((idx - 1))]}"
    fi
    start=$(awk -v s="$s0" 'BEGIN{printf "%.2f", s + 0.5}')
    maxdur=$(awk -v a="$s0" -v b="$s1" 'BEGIN{printf "%.2f", b - a - 1.0}')
    NEW+=("$start|$maxdur|$text")
  done
  LINES=("${NEW[@]}")
  echo "narration slots from $TIMELINE"
fi

i=0
for line in "${LINES[@]}"; do
  i=$((i + 1))
  IFS='|' read -r start maxdur text <<<"$line"
  mp3="$TMP/line-$i.mp3"
  "$TTS" --voice "$VOICE" --rate="+4%" --text "$text" --write-media "$mp3" >/dev/null 2>&1
  dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$mp3")
  if awk -v d="$dur" -v m="$maxdur" 'BEGIN{exit !(d > m)}'; then
    "$TTS" --voice "$VOICE" --rate="+15%" --text "$text" --write-media "$mp3" >/dev/null 2>&1
    dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$mp3")
    echo "line $i too long, sped up (${dur}s)" >&2
  fi
  echo "line $i: start=$start dur=${dur}s $text"
  inputs+=(-i "$mp3")
  ms=$(awk -v s="$start" 'BEGIN{printf "%d", s * 1000}')
  filters+="[$((i - 1)):a]adelay=${ms}|${ms},volume=1.0[v$i];"
  labels+="[v$i]"
done
filters+="${labels}amix=inputs=${i}:duration=longest:normalize=0,volume=2.2,alimiter=limit=0.95[voice];"

ffmpeg -y -hide_banner -loglevel error "${inputs[@]}" -i "$PICTURE" \
  -filter_complex "\
${filters}\
[$i:a]volume=0.35[music];\
[voice][music]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95[aout]" \
  -map "$i:v" -map "[aout]" -c:v copy -c:a aac -b:a 192k -shortest "$OUT.tmp.mp4"
mv "$OUT.tmp.mp4" "$OUT"
ffprobe -v error -show_entries format=duration,size -of default=nw=1 "$OUT"
echo "wrote $OUT"
