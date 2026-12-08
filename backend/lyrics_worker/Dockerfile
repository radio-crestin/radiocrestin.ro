# The lyrics worker (README.md): YouTube, the small model, LRCLIB and Chromaprint; no models, which it
# calls over HTTP (Dockerfile.models on an NVIDIA GPU, serve-models-mac.sh on a Mac). Build from
# backend/, which holds the pods' Chromaprint module too:
#   docker build -f lyrics_worker/Dockerfile -t radio-crestin-lyrics-worker .

# Chromaprint, the pods' version (1.5.1), with its own FFT (KissFFT): Debian's is built on FFmpeg's,
# which brings 140 MB of codec libraries along.
FROM python:3.12-slim-bookworm AS chromaprint
RUN apt-get update && apt-get install -y --no-install-recommends cmake g++ make curl ca-certificates
ARG CHROMAPRINT_VERSION=1.5.1
RUN curl -fsSL "https://github.com/acoustid/chromaprint/releases/download/v${CHROMAPRINT_VERSION}/chromaprint-${CHROMAPRINT_VERSION}.tar.gz" | tar xz \
    && cmake -S "chromaprint-${CHROMAPRINT_VERSION}" -B build -DCMAKE_BUILD_TYPE=Release -DFFT_LIB=kissfft -DCMAKE_INSTALL_PREFIX=/out \
       -DBUILD_TOOLS=OFF -DBUILD_TESTS=OFF \
    && cmake --build build -j "$(nproc)" && cmake --install build

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

COPY --from=chromaprint /out/lib/ /usr/local/lib/
RUN ldconfig
# ffmpeg decodes YouTube's audio: a static build, as Debian's ffmpeg package brings 250 MB of device
# and display libraries (SDL, PulseAudio, X11) along. yt-dlp needs neither it nor ffprobe: it keeps
# the audio stream as YouTube serves it.
COPY --from=mwader/static-ffmpeg:9.1 /ffmpeg /usr/local/bin/
# yt-dlp solves YouTube's JavaScript challenges with Deno.
COPY --from=denoland/deno:bin-2.9.8 /deno /usr/local/bin/deno

COPY lyrics_worker/requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt

COPY streaming/live_streaming/scripts/chromaprint_stream.py /app/chromaprint_stream.py
COPY lyrics_worker/lyrics_worker /app/lyrics_worker
WORKDIR /app
RUN useradd --create-home worker && mkdir -p /tmp/lyrics-worker && chown worker /tmp/lyrics-worker
USER worker
CMD ["python", "-m", "lyrics_worker"]
