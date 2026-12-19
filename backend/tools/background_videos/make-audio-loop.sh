#!/usr/bin/env bash
# Builds a seamless crackle loop exactly as long as the video loop, at about -16 LUFS, peaks under -1.5 dBFS.
# Usage: make-audio-loop.sh <crackle source> <work dir>
set -euo pipefail
src="$1"; work="$2"
rate=44100
loop_samples=2841776     # 64.439375 s: 1545 frames at 24000/1001 fps
fade_samples=88288       # 2.002 s: 48 frames, same as the video crossfade
start_sample=$((60 * rate))   # skip the recording's first minute
body_start=$((start_sample + fade_samples))

mkdir -p "$work"
ffmpeg -v error -y -i "$src" -filter_complex "
  [0:a]aresample=${rate},asplit[s1][s2];
  [s1]atrim=start_sample=${body_start}:end_sample=$((body_start + loop_samples)),asetpts=PTS-STARTPTS[body];
  [s2]atrim=start_sample=${start_sample}:end_sample=${body_start},asetpts=PTS-STARTPTS[head];
  [body][head]acrossfade=ns=${fade_samples}:c1=qsin:c2=qsin" \
  -c:a pcm_f32le "$work/loop-raw.wav"

integrated=$(ffmpeg -hide_banner -nostats -i "$work/loop-raw.wav" -af ebur128=framelog=quiet -f null - 2>&1 \
  | awk '/I:/ {v=$2} END {print v}')
gain=$(echo "-16 - ($integrated)" | bc)
echo "raw loudness ${integrated} LUFS, gain +${gain} dB"

ffmpeg -v error -y -i "$work/loop-raw.wav" -af "
  volume=${gain}dB,
  aresample=176400,alimiter=limit=-1.5dB:attack=1:release=50:level=false,aresample=${rate},
  atrim=end_sample=${loop_samples}" \
  -c:a pcm_s24le "$work/loop-norm.wav"

echo "samples: $(ffprobe -v error -show_entries stream=duration_ts -of csv=p=0 "$work/loop-norm.wav") (want ${loop_samples})"
ffmpeg -hide_banner -nostats -i "$work/loop-norm.wav" -af ebur128=peak=true:framelog=quiet -f null - 2>&1 | grep -E "I:|Peak:" | head -2
