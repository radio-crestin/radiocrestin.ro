#!/usr/bin/env bash
# Turns the seamless raw crackle loop (make-audio-loop.sh) into a crisp one, crisp-shaped.wav:
#   - cuts the fire's steady low roar (24 dB/oct high-pass at 250 Hz),
#   - pushes the floor between crackles down up to 18 dB (downward expander),
#   - lifts presence a little (+2.5 dB around 3.5 kHz) and evens out the loudest pops.
# It runs over the loop twice and keeps the second pass, so filter and expander state wraps: the result
# still loops seamlessly. Its level is set next by master-crackle-by-peaks.sh.
# Usage: shape-crackle.sh <loop-raw.wav> <work dir>
set -euo pipefail
raw="$1"; work="$2"
loop_samples=$(ffprobe -v error -show_entries stream=duration_ts -of csv=p=0 "$raw")
second_pass="atrim=start_sample=${loop_samples}:end_sample=$((2 * loop_samples)),asetpts=PTS-STARTPTS"

shape="highpass=f=250:poles=2,highpass=f=250:poles=2,
  agate=mode=downward:threshold=-36dB:ratio=3:range=-18dB:attack=0.5:release=60:knee=2.8:detection=peak,
  equalizer=f=3500:t=q:w=1:g=2.5,
  acompressor=threshold=-24dB:ratio=3:attack=1:release=80:knee=4:detection=peak"

ffmpeg -v error -y -stream_loop 1 -i "$raw" -af "${shape},${second_pass}" -c:a pcm_f32le "$work/crisp-shaped.wav"
