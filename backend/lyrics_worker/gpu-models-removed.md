# The lyrics worker's GPU models (removed December 2026)

What the worker's README said of its own models (vocal separation, Qwen3-ASR, forced alignment) while it ran
them on a GPU. Open it to see how they ran, or to bring them back; the code is in git before the commit that removed it.

They were removed because OpenRouter transcribes better, times as well, and takes seconds instead of minutes:
the measurements are in [README.md#transcription](README.md#transcription).

## From "What it does"

| Step | With |
|---|---|
| Separate the vocals, transcribe them, compare each source with what is sung | BS-RoFormer, Qwen3-ASR ([Models](#models)) |
| Time the version the apps show (the next one only if that fails), on the recording | YouTube Music's times, or MMS + CTC forced alignment ([Models](#models)) |

## Running it

The worker runs in Docker. Its models run where the GPU is ([Models](#models)): in Docker on an NVIDIA
GPU; on an Apple Silicon Mac outside Docker, whose containers cannot reach the Mac's GPU.

On a machine with an NVIDIA GPU, Docker and the NVIDIA Container Toolkit (the models' weights take about
8 GB of video memory in 16-bit; 16 GB leaves room to work):

```bash
cp backend/.env.example backend/.env    # its lyrics worker lines: BACKEND_URL, LYRICS_WORKER_API_KEY, the LLM key;
                                        # remove MODELS_URL and ASR_URL (they point at a Mac)
cd backend/lyrics_worker
docker compose --env-file ../.env --profile nvidia up -d --build
docker compose --env-file ../.env run --rm lyrics-worker python -m lyrics_worker check   # models and YouTube answer?
docker compose logs -f lyrics-worker
```

On an Apple Silicon Mac, with Docker Desktop and [uv](https://docs.astral.sh/uv/):

```bash
cp backend/.env.example backend/.env    # MODELS_URL and ASR_URL already point at this Mac
cd backend/lyrics_worker
./serve-models-mac.sh                   # the models on the GPU; keep it running (its own terminal)
docker compose --env-file ../.env up -d --build
```

The backend needs `LYRICS_WORKER_API_KEY` set to the same value. The models (~9 GB) download on first start:
into the `models` volume on NVIDIA, into `~/.cache` on a Mac; never into an image.

The worker reads its own settings from `backend/.env`, the backend's settings file (ignored by git), and
nothing else from it: the file also holds the backend's secrets. `docker-compose.yaml` passes only those
(`--env-file ../.env`), and a native run loads only those, under variables already set
(`config.WORKER_SETTINGS`). Keys go in the main checkout's file; new
worktrees get a copy (`.worktreeinclude` at the repository root), and an older worktree links to it:
`ln -sf <main checkout>/backend/.env backend/.env`.

Tests (no models, no network), from this folder:
`pip install requests numpy fastapi httpx2 python-multipart soundfile`, then `python -m pytest -q tests`.

## Models

| | NVIDIA GPU, in Docker (`Dockerfile.models`) | Apple Silicon Mac, outside Docker (`serve-models-mac.sh`) |
|---|---|---|
| Vocals: BS-RoFormer | `audio-separator`, PyTorch on CUDA | `mlx-audio-separator`, MLX |
| Transcription: Qwen3-ASR-1.7B | vLLM (the `asr` service) | `mlx-qwen3-asr`, MLX |
| Line timing: MMS-1B and CTC forced alignment | PyTorch on CUDA | PyTorch on Metal (MPS) |

The worker asks for them over HTTP: the model server ([`lyrics_models/server.py`](lyrics_models/server.py)
lists its API) separates the vocals and times the lines, and transcription goes through OpenAI's
transcription API, which vLLM serves and the model server copies on a Mac. A model server that does not
answer sends the song back to the queue, untouched, and the worker claims no song for a minute.

One song ("Păstorul meu", 3.4 minutes) on an M5 Pro, the worker in Docker:

| | Models on the Mac's GPU | Before, all in the worker on its CPU |
|---|---|---|
| Vocals, transcription and timing | 46 s | 289 s (Qwen3-ASR-0.6B) |
| The whole song (with search, Gemini, download) | 86 s | 328 s |
| Transcript against the real lyrics (`text.similarity`) | 0.61 | 0.37 |

On a Mac, PyTorch on Metal separated that song in 282 s; its MLX port in 28 s. The NVIDIA images are
built to vLLM's documentation and their packages resolve together, but have not run on a GPU yet.

The images: the worker's is 707 MB (no PyTorch; a static `ffmpeg`; Chromaprint built on its own FFT, whose
fingerprints are bit for bit the pods'). The models' (not built yet) installs vLLM, which brings PyTorch and CUDA, on a
slim Python rather than starting from vLLM's own image (11.5 GB compressed, with build tools); both GPU
services use it.

## From "Settings"

| Variable | Default | |
|---|---|---|
| `MODELS_URL`, `ASR_URL` | http://models:8790, http://asr:8000/v1 | The model server, and the transcription API: `docker-compose.yaml`'s nvidia services. On a Mac, `http://host.docker.internal:8790` and the same with `/v1` |
| `TIMING` | align | `align`: lines aligned on the separated vocals by the model server (GPU). `words`: placed by the words MAI-Transcribe heard, with their times (`word_timing.py`), with `ASR_PROVIDER=openrouter`: no GPU, no model server ([Transcription](#transcription)) |
| `ASR_PROVIDER`, `ASR_MODEL` | local, Qwen/Qwen3-ASR-1.7B | `local`: the transcription server at `ASR_URL`, on the separated vocals (vLLM serves the model it was started with). `openrouter`: a model OpenRouter serves, microsoft/mai-transcribe-2.5 by default, on the whole mix ([Transcription](#transcription)); with `OPENROUTER_API_KEY` |
| `GPU_JOBS`, `CPU_JOBS` | 1, 2 | Songs asking the models, and fingerprinting or LRCLIB's proof of work, at once. Each model serves one song at a time; with `GPU_JOBS=2` one song is separated while another is transcribed |
| `MIN_ALIGNMENT_SCORE` | -4.0 | Line times aligned worse than this are not kept |
| `SEPARATE_VOCALS` | 1 | 0 transcribes and times the song with its music |

The model server's own options (the models it loads, where it keeps them): `python -m lyrics_models --help`.
On NVIDIA, `ASR_GPU_MEMORY` (0.35) is vLLM's share of the GPU's memory; the model server takes the rest.
