# ── ffmpeg with libfdk_aac, built from source ──
# The pods encode HE-AAC (start_ffmpeg in scripts/entrypoint.sh), which only
# libfdk_aac does; Alpine's ffmpeg has no libfdk_aac. The downloads are checked
# against pinned SHA-256s, and FFmpeg's also against its release signature
# (ffmpeg/release-signing-key.asc, fingerprint FCF986EA15E6E293A5644F10B4322F04D67658D8).
# libfdk_aac needs --enable-nonfree: the binary must not be redistributed.
FROM mirror.gcr.io/library/alpine:3.25 AS ffmpeg

RUN apk add --no-cache build-base nasm pkgconf openssl-dev zlib-dev gnupg

ARG FDK_AAC_VERSION=3.0.0
ARG FDK_AAC_SHA256=70b95857b958fb8f794489307a87845dde4cc1fcea060f3f29f40e4b2fe16c82
RUN wget -qO /tmp/fdk-aac.tar.gz \
        "https://downloads.sourceforge.net/project/opencore-amr/fdk-aac/fdk-aac-$FDK_AAC_VERSION.tar.gz" && \
    echo "$FDK_AAC_SHA256  /tmp/fdk-aac.tar.gz" | sha256sum -c - && \
    mkdir /tmp/fdk-aac && tar xzf /tmp/fdk-aac.tar.gz -C /tmp/fdk-aac --strip-components=1 && \
    cd /tmp/fdk-aac && \
    ./configure --prefix=/opt/fdk-aac --disable-shared --enable-static && \
    make -j"$(nproc)" && make install

ARG FFMPEG_VERSION=9.1
ARG FFMPEG_SHA256=1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433
COPY ffmpeg/release-signing-key.asc /tmp/ffmpeg-key.asc
RUN wget -qO /tmp/ffmpeg.tar.xz "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz" && \
    wget -qO /tmp/ffmpeg.tar.xz.asc "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz.asc" && \
    echo "$FFMPEG_SHA256  /tmp/ffmpeg.tar.xz" | sha256sum -c - && \
    gpg --dearmor < /tmp/ffmpeg-key.asc > /tmp/ffmpeg-key.gpg && \
    gpgv --keyring /tmp/ffmpeg-key.gpg /tmp/ffmpeg.tar.xz.asc /tmp/ffmpeg.tar.xz && \
    mkdir /tmp/ffmpeg && tar xJf /tmp/ffmpeg.tar.xz -C /tmp/ffmpeg --strip-components=1

# Every decoder, demuxer, parser, protocol and filter (whatever a station sends,
# HLS input included); only the encoders and muxers the pods use (pcm_s16le, listed as s16le: raw PCM
# for scripts/audio_signature.py); lavfi as an
# input for ffmpeg/check.sh. TLS from Alpine's OpenSSL, linked dynamically so
# its fixes arrive with the base image; libfdk_aac linked in.
RUN cd /tmp/ffmpeg && \
    PKG_CONFIG_PATH=/opt/fdk-aac/lib/pkgconfig ./configure \
        --prefix=/usr/local \
        --pkg-config-flags=--static \
        --disable-debug --disable-doc --disable-ffplay --disable-ffprobe \
        --disable-autodetect --enable-zlib --enable-openssl \
        --enable-nonfree --enable-libfdk-aac \
        --disable-encoders --enable-encoder=libfdk_aac,pcm_s16le,wrapped_avframe \
        --disable-muxers --enable-muxer=hls,mpegts,null,pcm_s16le \
        --disable-devices --enable-indev=lavfi && \
    make -j"$(nproc)" && make install

FROM mirror.gcr.io/library/alpine:3.25

# Alpine's fixes reach its package repository before the base image: on 2026-12-08
# alpine:3.21 still had busybox 1.37.0-r14 (CVE-2026-140044, fixed in r15).
# chromaprint-libs: the pods' audio signatures (scripts/chromaprint_stream.py).
RUN apk upgrade --no-cache \
 && apk add --no-cache bash nginx nginx-mod-http-brotli nginx-mod-http-zstd python3 py3-pip gettext \
    libssl3 libcrypto3 zlib chromaprint-libs

COPY --from=ffmpeg /usr/local/bin/ffmpeg /usr/local/bin/ffmpeg
COPY ffmpeg/check.sh /tmp/ffmpeg-check.sh
RUN sh /tmp/ffmpeg-check.sh && rm /tmp/ffmpeg-check.sh

# Python dependencies for the scraper engine + posthog reporting.
# Using --break-system-packages since this is a container.
COPY requirements.txt /tmp/requirements.txt
RUN pip3 install --no-cache-dir --break-system-packages -r /tmp/requirements.txt && \
    rm /tmp/requirements.txt

RUN mkdir -p /data/hls/aac /data/cache/playlist /data/cache/s3 /tmp/nginx

COPY scripts/ /app/scripts/
COPY nginx/ /app/nginx/
COPY player.html /app/player.html
COPY master.m3u8 /app/master.m3u8
RUN chmod +x /app/scripts/*.sh

HEALTHCHECK --start-period=30s --interval=15s --timeout=5s --retries=3 \
  CMD /app/scripts/healthcheck.sh

CMD ["/app/scripts/entrypoint.sh"]
