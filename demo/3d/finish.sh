#!/usr/bin/env bash
# Finish the 3D film: frames -> graded 1080p24 cut with the end-card overlay,
# then a synthesized ambient score. Everything is generated from this repo.
set -euo pipefail
cd "$(dirname "$0")"

FRAMES=${FRAMES:-/data/workspace/resident-3d-frames}
OUT=${OUT:-/data/workspace/resident-3d.mp4}
STAGE="${OUT%.mp4}.staging.mp4"
OVERLAY=endcard.png
FADE_AT=16.0
DUR=22

# 1a. interpolate 12 -> 24 fps at native resolution (1080p interpolation OOMs on this box)
ffmpeg -y -hide_banner -loglevel error \
  -framerate 12 -i "$FRAMES/f_%04d.jpg" \
  -vf "minterpolate=fps=24:mi_mode=mci:mc_mode=aobmc:vsbmc=1" \
  -c:v libx264 -preset fast -crf 14 /data/tmp/3d-interp.mp4

# 1b. upscale, composite the overlay, grade, grain
ffmpeg -y -hide_banner -loglevel error \
  -i /data/tmp/3d-interp.mp4 \
  -loop 1 -i "$OVERLAY" \
  -filter_complex "\
[0:v]scale=1920:1080:flags=lanczos,split[head0][end0];\
[head0]trim=end=${FADE_AT},setpts=PTS-STARTPTS[head];\
[end0]trim=start=${FADE_AT},setpts=PTS-STARTPTS,eq=gamma=1.5:brightness=0.02:saturation=1.05[end1];\
[head][end1]concat=n=2:v=1:a=0[base];\
[1:v]format=rgba,fade=t=in:st=${FADE_AT}:d=1.6:alpha=1[ov];\
[base][ov]overlay=0:0:shortest=1,\
eq=contrast=1.05:saturation=1.15:brightness=0.055:gamma=1.08,\
vignette=PI/4.6,\
noise=alls=5:allf=t+u,\
fade=t=out:st=$((DUR-1)):d=1,\
format=yuv420p[v]" \
  -map "[v]" -t "$DUR" -r 24 -c:v libx264 -preset medium -crf 18 -movflags +faststart \
  /data/tmp/3d-picture.mp4

# 2. score: low drone with a slow swell into the end card, plus air and a pulse
ffmpeg -y -hide_banner -loglevel error \
  -f lavfi -i "aevalsrc=0.10*sin(2*PI*55*t)+0.06*sin(2*PI*82.5*t)+0.04*sin(2*PI*110*t)*(0.5+0.5*sin(2*PI*0.05*t)):s=44100:d=${DUR}" \
  -f lavfi -i "aevalsrc=0.035*sin(2*PI*220*t)*(0.5+0.5*sin(2*PI*0.11*t))+0.02*sin(2*PI*330*t)*(0.5+0.5*sin(2*PI*0.07*t)):s=44100:d=${DUR}" \
  -f lavfi -i "anoisesrc=color=brown:amplitude=0.05:d=${DUR}:s=44100" \
  -f lavfi -i "aevalsrc=0.05*sin(2*PI*60*mod(t\,0.75)):s=44100:d=${DUR}" \
  -filter_complex "\
[0:a]volume='if(lt(t,${FADE_AT}),0.55,min(1,0.55+(t-${FADE_AT})*0.35))':eval=frame[d];\
[1:a]lowpass=f=900,volume='if(lt(t,${FADE_AT}),0.5,min(1,0.5+(t-${FADE_AT})*0.4))':eval=frame[s];\
[2:a]lowpass=f=380,volume=0.45[n];\
[3:a]lowpass=f=180,volume=0.25[p];\
[d][s][n][p]amix=inputs=4:duration=longest,aecho=0.8:0.6:60|140:0.25|0.15,volume=9,afade=t=in:d=1.2,afade=t=out:st=$((DUR-2)):d=2[a]" \
  -map "[a]" -t "$DUR" -c:a pcm_s16le /data/tmp/3d-score.wav

# 3. mux
ffmpeg -y -hide_banner -loglevel error \
  -i /data/tmp/3d-picture.mp4 -i /data/tmp/3d-score.wav \
  -c:v copy -c:a aac -b:a 192k -shortest "$STAGE"
mv "$STAGE" "$OUT"

ffprobe -v error -show_entries format=duration,size -of default=nw=1 "$OUT"
echo "wrote $OUT"
