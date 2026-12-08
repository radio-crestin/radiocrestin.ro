"""The lyrics worker's models, served over HTTP (server.py) where the GPU is: in a container on an
NVIDIA GPU (Dockerfile.models), or on an Apple Silicon Mac outside Docker, whose containers cannot
reach its GPU (serve-models-mac.sh).

- vocals: Mel/BS-RoFormer source separation (separation.py), so the speech models hear the singing
  without the band;
- line timing: MMS (facebook/mms-1b-all, a CTC model with a Romanian and an English adapter) and
  forced alignment (alignment.py, ctc.py);
- transcription, on a Mac: Qwen3-ASR on MLX (transcription.py), behind the same OpenAI-compatible
  API that vLLM serves it with on an NVIDIA GPU.
"""
