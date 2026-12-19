#!/usr/bin/env bash
# VMAF of one encoded quality against the seamless loop built from the source at the same size,
# over the first FRAMES frames (default 480 = 20 s), every 4th frame.
# Usage: vmaf.sh <4K source> <encoded mp4> <width> <height>
set -euo pipefail
src="$1"; encoded="$2"; width="$3"; height="$4"
frames="${FRAMES:-480}"
offset=$(echo "scale=6; 1497 * 1001 / 24000" | bc)
fade=$(echo "scale=6; 48 * 1001 / 24000" | bc)
model=version=vmaf_v0.6.1
[ "$width" = 3840 ] && model=version=vmaf_4k_v0.6.1

ffmpeg -hide_banner -nostats -hwaccel videotoolbox -i "$src" -hwaccel videotoolbox -i "$src" -i "$encoded" -filter_complex "
  [0:v]trim=start_frame=48:end_frame=1593,setpts=PTS-STARTPTS[body];
  [1:v]trim=start_frame=0:end_frame=48,setpts=PTS-STARTPTS[head];
  [body][head]xfade=transition=fade:duration=${fade}:offset=${offset},
    scale=${width}:${height}:flags=lanczos,format=yuv420p,trim=end_frame=${frames},setpts=PTS-STARTPTS[ref];
  [2:v]format=yuv420p,trim=end_frame=${frames},setpts=PTS-STARTPTS[dist];
  [dist][ref]libvmaf=model=${model}:n_subsample=4:n_threads=8" -f null - 2>&1 | grep -E "VMAF score"
