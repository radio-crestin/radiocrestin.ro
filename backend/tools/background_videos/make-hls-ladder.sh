#!/usr/bin/env bash
# Encodes the fireplace's seamless loop as an HLS ladder, each quality one fMP4 file that the playlist
# addresses by byte range: a TV can stream it, or download the one file and loop it from disk.
#   2160p HEVC 10-bit and 1080p HEVC 10-bit (hardware encoder), 1080p and 720p H.264 (x264) for older TVs.
# The loop: the clip's last 2 s crossfade into its first 2 s (1545 frames, 64.44 s at 24000/1001 fps).
# Keyframes every 2 s and 4 s segments, aligned across qualities so players can switch between them.
# Usage: make-hls-ladder.sh <4K source> <out dir> [quality names…]
set -euo pipefail
src="$1"; out="$2"; shift 2
wanted=("${@:-2160p-hevc 1080p-hevc 1080p-avc 720p-avc}")
wanted=(${wanted[*]})

total_frames=1593
fade_frames=48
loop_frames=$((total_frames - fade_frames))
offset=$(echo "scale=6; ($loop_frames - $fade_frames) * 1001 / 24000" | bc)
fade=$(echo "scale=6; $fade_frames * 1001 / 24000" | bc)
mkdir -p "$out"

loop_filter() {  # <width> <height> <pixel format>
  echo "[0:v]trim=start_frame=${fade_frames}:end_frame=${total_frames},setpts=PTS-STARTPTS[body];
        [1:v]trim=start_frame=0:end_frame=${fade_frames},setpts=PTS-STARTPTS[head];
        [body][head]xfade=transition=fade:duration=${fade}:offset=${offset},
        scale=$1:$2:flags=lanczos,format=$3[v]"
}

encoder_args() {  # <quality name>
  case "$1" in
    2160p-hevc) echo "-c:v hevc_videotoolbox -profile:v main10 -b:v ${B2160:-10M} -prio_speed 0 -allow_sw 0 -tag:v hvc1" ;;
    1080p-hevc) echo "-c:v hevc_videotoolbox -profile:v main10 -b:v ${B1080H:-3500K} -prio_speed 0 -allow_sw 0 -tag:v hvc1" ;;
    1080p-avc)  echo "-c:v libx264 -preset slow -profile:v high -level:v 4.0 -crf 23 -maxrate 6M -bufsize 12M
                      -x264-params keyint=48:min-keyint=48:scenecut=0:open-gop=0:bframes=0" ;;
    720p-avc)   echo "-c:v libx264 -preset slow -profile:v high -level:v 3.1 -crf 23 -maxrate 3M -bufsize 6M
                      -x264-params keyint=48:min-keyint=48:scenecut=0:open-gop=0:bframes=0" ;;
  esac
}

size_of() {  # <quality name> → "<width> <height> <pixel format>"
  case "$1" in
    2160p-*) echo "3840 2160" ;; 1080p-*) echo "1920 1080" ;; 720p-*) echo "1280 720" ;;
  esac
}

for name in "${wanted[@]}"; do
  read -r width height < <(size_of "$name")
  case "$name" in *-hevc) pix=p010le ;; *) pix=yuv420p ;; esac
  echo "== $name ${width}x${height}"
  # shellcheck disable=SC2046
  ffmpeg -hide_banner -loglevel error -y \
    -hwaccel videotoolbox -i "$src" -hwaccel videotoolbox -i "$src" \
    -filter_complex "$(loop_filter "$width" "$height" "$pix")" -map "[v]" -frames:v "$loop_frames" \
    $(encoder_args "$name") -g 48 -force_key_frames "expr:eq(mod(n,48),0)" \
    -color_primaries bt709 -color_trc bt709 -colorspace bt709 -an \
    -f hls -hls_time 4 -hls_playlist_type vod -hls_segment_type fmp4 -hls_flags single_file \
    -hls_segment_filename "$out/$name.mp4" "$out/$name.m3u8"
  ls -la "$out/$name.mp4" | awk '{printf "   %.1f MB\n", $5/1e6}'
done
