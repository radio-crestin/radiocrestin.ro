# The lyrics worker (README.md). Build from backend/, which holds the pods' Chromaprint module too:
#   docker build -f lyrics_worker/Dockerfile -t radio-crestin-lyrics-worker .
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 MODEL_DIR=/models HF_HOME=/models/huggingface

# ffmpeg decodes YouTube's audio; libchromaprint1 fingerprints it as the pods do.
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libchromaprint1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
# yt-dlp solves YouTube's JavaScript challenges with Deno.
COPY --from=denoland/deno:bin-2.9.8 /deno /usr/local/bin/deno

# CUDA 12.6 runs on most GPU servers' drivers; newer PyTorch builds need CUDA 13.2+ drivers.
# Without a GPU the same image runs on the CPU.
ARG TORCH_VERSION=2.14.1
ARG TORCH_INDEX=https://download.pytorch.org/whl/cu126
RUN pip install "torch==${TORCH_VERSION}" --index-url "${TORCH_INDEX}"
COPY lyrics_worker/requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt

COPY streaming/live_streaming/scripts/chromaprint_stream.py /app/chromaprint_stream.py
COPY lyrics_worker/lyrics_worker /app/lyrics_worker
WORKDIR /app
RUN useradd --create-home worker && mkdir -p /models /tmp/lyrics-worker && chown worker /models /tmp/lyrics-worker
USER worker
# Models (~8 GB) are downloaded on first use: keep them on a volume.
VOLUME /models
CMD ["python", "-m", "lyrics_worker"]
