FROM mirror.gcr.io/library/alpine:3.25

# Alpine's fixes reach its package repository before the base image: on 2026-12-08
# alpine:3.21 still had busybox 1.37.0-r14 (CVE-2026-140044, fixed in r15).
RUN apk upgrade --no-cache \
 && apk add --no-cache bash nginx nginx-mod-http-brotli nginx-mod-http-zstd python3 py3-pip gettext \
    chromaprint-libs

# Install ffmpeg with libfdk_aac for the HE-AAC encoding (see start_ffmpeg in
# scripts/entrypoint.sh): Alpine's own ffmpeg has no libfdk_aac. A static build
# from ffmpeg-for-homebridge (FFmpeg 8.0), checked against the release's SHA-256.
ARG FFMPEG_FOR_HOMEBRIDGE=v2.2.2
RUN arch=$(uname -m) && \
    case "$arch" in \
        x86_64) sha256=b29b9d64111410a322e5e5558d1c4f968864ca44630329dc6cd31295997999a3 ;; \
        aarch64) sha256=3ed1724533921b6b54d1fd35802af62abd29e8672e0afb94bb2f8c18158323a3 ;; \
        *) echo "No ffmpeg build pinned for $arch" >&2; exit 1 ;; \
    esac && \
    echo "Installing ffmpeg $FFMPEG_FOR_HOMEBRIDGE for $arch..." && \
    wget -qO /tmp/ffmpeg.tar.gz \
        "https://github.com/homebridge/ffmpeg-for-homebridge/releases/download/$FFMPEG_FOR_HOMEBRIDGE/ffmpeg-alpine-$arch.tar.gz" && \
    echo "$sha256  /tmp/ffmpeg.tar.gz" | sha256sum -c - && \
    tar xzf /tmp/ffmpeg.tar.gz -C / --no-same-owner && \
    rm /tmp/ffmpeg.tar.gz && \
    ffmpeg -hide_banner -encoders | grep -q libfdk_aac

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
