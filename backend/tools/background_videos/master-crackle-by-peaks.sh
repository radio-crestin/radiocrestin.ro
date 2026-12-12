#!/usr/bin/env bash
# Masters the shaped crackle (crisp-shaped.wav) by its peaks, not its loudness: GAIN_DB lifts it so its
# crackles peak where the previous crackle's did (99th percentile of 10 ms peaks above 250 Hz about -6 dBFS),
# and a 4x-oversampled limiter at -1 dBFS catches the rarest pops. LUFS suits a steady sound, not sparse
# clicks: matching -16 LUFS squashed the crackles flat. The loop wraps: processed twice, the second kept.
# Usage: master-crackle-by-peaks.sh <work dir>   (writes crackle-final.wav)
set -euo pipefail
work="$1"
gain="${GAIN_DB:-15}"
shaped="$work/crisp-shaped.wav"
samples=$(ffprobe -v error -show_entries stream=duration_ts -of csv=p=0 "$shaped")

ffmpeg -v error -y -stream_loop 1 -i "$shaped" -af "
  volume=${gain}dB,
  aresample=176400,alimiter=limit=-1dB:attack=1:release=60:level=false,aresample=44100,
  atrim=start_sample=${samples}:end_sample=$((2 * samples)),asetpts=PTS-STARTPTS" \
  -c:a pcm_s24le "$work/crackle-final.wav"

ffmpeg -hide_banner -nostats -i "$work/crackle-final.wav" -af ebur128=peak=true:framelog=quiet -f null - 2>&1 \
  | grep -E "I:|LRA:|Peak:" | head -3
