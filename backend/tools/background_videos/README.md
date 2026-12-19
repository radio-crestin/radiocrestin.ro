# TV background videos: how the fireplace's files are made

How the fireplace's video loop (HLS in four qualities), poster and crackle sound were made, uploaded and
measured. Open it to remake them, change a quality, or add another background video.

The API hands these files out (`seed_background_videos.json`, `services/background_videos.py`): every file
lives in our public bucket under `public/background-videos/<slug>/<version>/` and reaches the TVs through our
CDN (`cdn.radiocrestin.ro/background-videos/…`, the image proxy's media pass-through, kept a year by Cloudflare).
A changed file is a new version folder, never an overwrite: the CDN and the TVs keep every file forever.

## The current fireplace (`fireplace-embers/37941143ed`, 2026-12-08)

- **Video**: Pexels 26583810 (IslandHopper X), its 3840×2160 original (`11964989_3840_2160_24fps.mp4`, 66.44 s,
  1593 frames at 24000/1001). The loop: frames 48–1592, the last 48 (2.002 s) crossfaded into frames 0–47:
  1545 frames, 64.439375 s, seamless.
- **Qualities** (each one fMP4 file the HLS addresses by byte range; keyframe every 48 frames, 4 s segments,
  first frame at t = 0, no audio). VMAF against the source loop at the same size, first 480 frames:

  | Name | Encoder | Bitrate | Size | VMAF |
  |---|---|---|---|---|
  | 2160p-hevc | hevc_videotoolbox Main 10, 10 Mbps | 10.06 Mbps | 81.0 MB | 96.1 |
  | 1080p-hevc | hevc_videotoolbox Main 10, 3.5 Mbps | 3.53 Mbps | 28.4 MB | 96.0 |
  | 1080p-avc | libx264 slow, CRF 23, no B-frames | 3.29 Mbps | 26.5 MB | 96.1 |
  | 720p-avc | libx264 slow, CRF 23, no B-frames | 1.35 Mbps | 10.9 MB | 96.0 |

  14 Mbps gave 96.8 and 8 Mbps 95.6 for 2160p: past 10 Mbps the file grows faster than the picture improves.
  x264 has no B-frames because with them ffmpeg's HLS fMP4 starts the first frame at 0.083 s, a hitch at every
  loop. Apple's `mediastreamvalidator` finds no error; `hlsreport`'s "must" items (an audio track, I-frame
  playlists) do not apply to a muted background loop.
- **Sound**: Freesound 496130 "Fireplace for Six Minutes (Stereo)" (petebuchwald, CC0), its 192 kbps preview
  (the original needs a login). 64.44 s from 1:00, crossfaded (equal power) into a loop as long as the video's.
  Shaped crisp: the fire's low roar cut (24 dB/oct high-pass at 250 Hz), the floor between crackles down up to
  18 dB, +2.5 dB at 3.5 kHz. Mastered by its peaks (+15 dB: its crackles' 99th-percentile 10 ms peak at
  -6.3 dBFS, as in the first crackle file), a limiter at -1 dBFS: about -28 LUFS, loudness range 6.8 LU.
  The apps play it as a share of the radio (`FireplaceSoundLevel`), so its crackles sound as loud as before,
  without the roar. Mastering it to -16 LUFS instead flattened the crackles into static.
- **Poster**: the loop's first frame (source frame 48), JPEG.

## Remaking it

Tools: ffmpeg with libx264, VideoToolbox and libvmaf (Homebrew's), Apple's HTTP Live Streaming tools
(`mediastreamvalidator`), the aws CLI, and a checkout of the infrastructure repository for the bucket's credentials.
Downloaded media goes in its own folder; these scripts take paths as arguments.

```sh
# 1. The video: the four qualities and their playlists (HEVC in a minute, x264 a few).
./make-hls-ladder.sh <src>/video-4k.mp4 <out>          # or name qualities: … <out> 2160p-hevc
python3 -I hevc_codec_string.py <out>/2160p-hevc.mp4   # codec strings for write_master.py's table
python3 -I write_master.py <out>                       # master.m3u8 with measured peak/average bitrates
./vmaf.sh <src>/video-4k.mp4 <out>/2160p-hevc.mp4 3840 2160
(cd <out> && mediastreamvalidator master.m3u8)          # then delete the validation_data.json it leaves

# 2. The sound.
./make-audio-loop.sh <src>/crackle-hq.ogg <work>        # loop-raw.wav, sample-exact (2841776 samples)
./shape-crackle.sh <work>/loop-raw.wav <work>           # crisp-shaped.wav
./master-crackle-by-peaks.sh <work>                     # crackle-final.wav (GAIN_DB=15)
ffmpeg -i <work>/crackle-final.wav -c:a aac_at -b:a 192k -movflags +faststart <out>/fire-crackle.m4a

# 3. The poster, the version, the upload.
ffmpeg -i <src>/video-4k.mp4 -vf "select=eq(n\,48)" -frames:v 1 -q:v 2 <out>/poster.jpg
V=$(cd <out> && cat master.m3u8 *.m3u8 *.mp4 poster.jpg fire-crackle.m4a | shasum -a 256 | cut -c1-10)
./upload.sh <out> background-videos/fireplace-embers/$V   # Content-Type + a year's immutable Cache-Control
```

Then put the new folder (and the qualities' bytes/bitrates) in `seed_background_videos.json`, deploy, and run
`manage.py seed_background_videos` in a backend pod. Check the CDN: `curl -I
https://cdn.radiocrestin.ro/background-videos/fireplace-embers/$V/master.m3u8` answers 200,
`application/vnd.apple.mpegurl`, and `cf-cache-status: HIT` from the second request.

The zsh trap: `$X:c1` or `$N:end_sample` in an inline ffmpeg filter is a zsh history modifier; these scripts
run under bash, and write variables as `${X}` inside filters.
