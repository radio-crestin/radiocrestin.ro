#!/bin/sh
# The lyrics worker's models on this Mac's GPU (Apple Silicon): Docker's containers cannot reach it,
# so the models run here and the worker's container calls them at http://host.docker.internal:8790
# (README.md#on-a-mac). uv keeps the packages; the models are kept in ~/.cache (Hugging Face's, and
# radio-crestin-lyrics for the separation model). Extra arguments go to the server: --help.
set -e
cd "$(dirname "$0")"
exec uv run --quiet --no-project --python 3.12 --with-requirements requirements-mac.txt \
    python -m lyrics_models --host 127.0.0.1 --port 8790 --transcription mlx "$@"
