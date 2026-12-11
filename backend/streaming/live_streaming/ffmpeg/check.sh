#!/bin/sh
# Fails (exit 1) unless ffmpeg has everything the pods use, then encodes a
# test tone the way start_ffmpeg (scripts/entrypoint.sh) does: the gain and
# limiter filters, HE-AAC through libfdk_aac, HLS with MPEG-TS segments.
# Run by the Dockerfile after ffmpeg is installed.
set -eu

missing=""

# need <ffmpeg list option> <names...>: each name must be in that list
# (a line of flags then the name; -protocols lists bare names).
need() {
    list=$1
    shift
    available=$(ffmpeg -hide_banner "$list" 2>/dev/null)
    for name in "$@"; do
        echo "$available" | grep -Eq "^ *([A-Z.]+ +)?$name( |$)" || missing="$missing $list:$name"
    done
}

# Station streams: MP3, AAC / HE-AAC (ADTS, LATM), Opus, Vorbis, FLAC.
need -decoders mp3float mp3 aac aac_latm opus vorbis flac
# Containers they come in, HLS input included (MPEG-TS or fMP4 segments).
need -demuxers mp3 aac ogg flac matroska,webm mov,mp4,m4a,3gp,3g2,mj2 hls mpegts wav
# http(s) with TLS (ICY metadata is the http protocol's), AES-128 HLS, the relay's pipe.
need -protocols http https tls tcp crypto file pipe
# start_ffmpeg's output; metadata_monitor.py's -f null (PCM audio, wrapped video).
need -encoders libfdk_aac pcm_s16le wrapped_avframe
need -muxers hls mpegts null s16le
# AUDIO_GAIN_DB (audio_gain.sh), metadata_monitor.py's silence detection, resampling.
need -filters volume alimiter silencedetect aresample aformat

if [ -n "$missing" ]; then
    echo "ffmpeg is missing:$missing" >&2
    exit 1
fi

out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
ffmpeg -hide_banner -loglevel error -f lavfi -i "sine=frequency=440:duration=7" \
    -af "volume=3dB,alimiter=limit=0.891:level=0" \
    -c:a libfdk_aac -profile:a aac_he -b:a 64k -ac 2 -ar 44100 \
    -f hls -hls_time 6 -hls_segment_type mpegts \
    -hls_segment_filename "$out/check-%d.ts" "$out/check.m3u8"
probe=$(ffmpeg -hide_banner -i "$out/check-0.ts" -f null - 2>&1)
echo "$probe" | grep -q "Audio: aac (HE-AAC)" || {
    echo "ffmpeg did not encode HE-AAC:" >&2
    echo "$probe" >&2
    exit 1
}
# scripts/audio_signature.py decodes a segment to 16-bit mono PCM through a pipe.
pcm=$(ffmpeg -nostdin -loglevel error -i "$out/check-0.ts" -ac 1 -ar 11025 -f s16le pipe:1 | wc -c)
[ "$pcm" -gt 100000 ] || {
    echo "ffmpeg did not decode a segment to s16le PCM (got $pcm bytes)" >&2
    exit 1
}
echo "ffmpeg check passed: $(ffmpeg -hide_banner -version | head -1)"
