# Lyrics worker

Finds the songs the stations play on YouTube, gathers and checks their lyrics, transcribes the ones that are missing or wrong, times them on the recording, and stores it all through the backend.
Open it to run, deploy or tune the worker; the backend side is in `backend/api/superapp/apps/radio_crestin/services/song_recordings.py`.

## What it does

The steps for one song, and why, are in [`lyrics_worker/pipeline.py`](lyrics_worker/pipeline.py). In short:

| Step | With |
|---|---|
| Find the recording on YouTube Music and YouTube | `ytmusicapi`, `yt-dlp` |
| Check that the upload is the song (or that it is not a song at all), and that it names the song | Claude Haiku 5.5 or Gemini Flash, then `text.names_song` |
| Download its audio and cover, keep its channel | `yt-dlp` |
| Lyrics from YouTube Music and LRCLIB (free); the video's description only when neither has the words sung | `ytmusicapi`, LRCLIB API, the small model |
| Separate the vocals, transcribe them, compare each source with what is sung | BS-RoFormer, Qwen3-ASR ([Models](#models)) |
| Our own lyrics when every source is missing or wrong | the transcript, tidied by the small model |
| Time the version the apps show (the next one only if that fails), on the recording | YouTube Music's times, or MMS + CTC forced alignment ([Models](#models)) |
| Fingerprint the recording, for live lyrics sync | Chromaprint (the pods' `chromaprint_stream.py`) |
| Publish our lyrics to LRCLIB where it had none that match | LRCLIB publish API |

The backend shows the best lyrics of a song: typed in the admin, then ours, then YouTube's, then LRCLIB's
(`services/song_lyrics_versions.py`). Ours are the last resort: on 15 songs with YouTube Music's lyrics, ours
differed from them by a median 25% of words (the raw transcript by 66%).

### Transcription

Measured on 15 songs whose YouTube Music lyrics (written by people) are the reference, December 2026:

| Transcription | Words wrong (WER, median) | Lyrics' words heard | Words not in the lyrics | Time a song | Price a song |
|---|---|---|---|---|---|
| Qwen3-ASR 1.7B on the separated vocals (`local`) | 66% | 73% | 43% | about 2 min of Mac GPU with the separation | our GPU |
| The same, tidied into lyrics by Gemini (ours) | 25% | 89% | 16% | + 8 s | + $0.0016 |
| MAI-Transcribe 2.5 on the whole mix (`openrouter`) | 22% | 95% | 9% | 1 to 3 s | $0.0066 ($0.10 an hour of audio) |
| The same, tidied into lyrics by Gemini (ours with `ASR_PROVIDER=openrouter`) | 14% | 97% | 3% | + 8 s | + $0.0016 |

Every transcription API OpenRouter serves that we tried, on the whole mix of the same 16 songs (December 2026):

| `ASR_MODEL` | Words wrong | Price a song | Seconds | Word times |
|---|---|---|---|---|
| microsoft/mai-transcribe-2.5 | 22% (14% once Gemini tidies it) | $0.0058 | 1.2 | yes |
| microsoft/mai-transcribe-2 | 23% | $0.0058 | 1.2 | yes |
| elevenlabs/scribe-v2 | 23% | $0.0128 | 5.8 | yes |
| qwen/qwen3-asr-1.7b (10 songs; it refused the others' audio) | 37% | $0.0017 | 4.5 | yes |
| x-ai/grok-stt-2.0 | 38% | $0.0058 | 2.6 | yes |
| openai/whisper-large-v3-turbo, openai/whisper-large-v3 | 43%, 44% | $0.0007, $0.0017 | 4 | yes |
| nvidia/nemotron-3.5-transcribe | 44% | $0.0036 | 3.1 | yes |
| openai/gpt-transcribe, mistralai/voxtral-mini-transcribe-3-0 | 46%, 48% | $0.0157, $0.0122 | 5.7, 3.3 | no |
| nvidia/parakeet-tdt-0.6b-v3 | 71% | $0.0036 | 2.5 | yes |

Gemini 3.8 Flash alone (it hears the song and writes the lyrics in one question) gets 13% wrong for $0.0055, but
gives no word times, so it cannot time them.

Does the GPU time lyrics better? The same YouTube Music lines timed both ways on the 6 songs with YouTube Music's
own times (same recording): our GPU (separated vocals + MMS) timed 232 of 244 lines, a median 0.21 s off, 83%
within 0.5 s, 91% within 1 s; MAI's word times (`TIMING=words`) timed all 244, a median 0.20 s off, 79% within
0.5 s, 86% within 1 s. Across the 43 songs the worker timed, the two agree within 0.5 s on 80% of 1410 lines.
Without the GPU the worker needs no model server: OpenRouter transcribes and times, the small model answers,
Chromaprint fingerprints on the CPU; a song takes seconds instead of about 2 minutes, for about $0.008.

What a song costs (measured on 79 songs, December 2026): about 2 minutes of GPU on a Mac (vocals,
transcription, timing) and 3 to 4 questions to the small model. With Gemini 3.8 Flash at low thinking those cost
$0.0019 a song, $1.87 per 1000 songs ($3.75 from January 2027, when its price doubles). Picking the upload is
half of it; writing ours and arranging found lyrics for timing are $0.0016-0.0018 each.

The streaming pods' audio is matched against the fingerprint to time
synced lyrics on each station (`services/audio_sync.py`).

The queue: every 10 minutes the songs played this week join it, most played first. Admin > Song recordings
shows what the worker did with each, and sends songs back ("Process again", "Transcribe the lyrics again").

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

## Settings

Environment variables, in `backend/.env`; `backend/.env.example` has the usual ones.

| Variable | Default | |
|---|---|---|
| `BACKEND_URL`, `LYRICS_WORKER_API_KEY` | required | The backend and its key |
| `MODELS_URL`, `ASR_URL` | http://models:8790, http://asr:8000/v1 | The model server, and the transcription API: `docker-compose.yaml`'s nvidia services. On a Mac, `http://host.docker.internal:8790` and the same with `/v1` |
| `TIMING` | align | `align`: lines aligned on the separated vocals by the model server (GPU). `words`: placed by the words MAI-Transcribe heard, with their times (`word_timing.py`), with `ASR_PROVIDER=openrouter`: no GPU, no model server ([Transcription](#transcription)) |
| `ASR_PROVIDER`, `ASR_MODEL` | local, Qwen/Qwen3-ASR-1.7B | `local`: the transcription server at `ASR_URL`, on the separated vocals (vLLM serves the model it was started with). `openrouter`: a model OpenRouter serves, microsoft/mai-transcribe-2.5 by default, on the whole mix ([Transcription](#transcription)); with `OPENROUTER_API_KEY` |
| `WORKER_NAME` | host name | How the backend's admin names this worker |
| `SONGS_IN_FLIGHT` | 6 | Songs in the works at once |
| `SEARCH_CONCURRENCY`, `DOWNLOAD_CONCURRENCY`, `LLM_CONCURRENCY` | 4, 2, 4 | Songs in each network stage at once |
| `GPU_JOBS`, `CPU_JOBS` | 1, 2 | Songs asking the models, and fingerprinting or LRCLIB's proof of work, at once. Each model serves one song at a time; with `GPU_JOBS=2` one song is separated while another is transcribed |
| `LYRICS_LANGUAGES` | ro | `ro`, `en` or `ro,en`: songs in other languages get no lyrics of ours |
| `LLM_PROVIDER`, `LLM_MODEL` | anthropic, claude-haiku-5-5 | Or `gemini`, gemini-3.8-flash (a fixed model: the SDK calls API v1, which serves no `-latest` alias), or `openrouter`, google/gemini-3.8-flash (about 10% dearer than Google's own, one key with transcription); with `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` or `OPENROUTER_API_KEY` |
| `MIN_MATCH_CONFIDENCE` | 0.7 | How sure the small model must be that an upload is the song |
| `LYRICS_MATCH_THRESHOLD`, `LYRICS_MISMATCH_THRESHOLD` | 0.15, 0.07 | How alike (5-letter pieces, `text.similarity`) lyrics and the transcript are when they match, and under which they are another song; between, the lyrics stay shown but are not timed |
| `MIN_ALIGNMENT_SCORE` | -4.0 | Line times aligned worse than this are not kept |
| `SEPARATE_VOCALS` | 1 | 0 transcribes and times the song with its music |
| `LRCLIB_APP_ID`, `LRCLIB_API_KEY`, `LRCLIB_PUBLISH` | none, none, 1 | LRCLIB as our registered application; 0 publishes nothing |
| `YOUTUBE_POT_PROVIDER_URL` | the plugin's | The PO Token server (`pot-provider` in `docker-compose.yaml`) |
| `YOUTUBE_COOKIES`, `YOUTUBE_PROXY` | none | A signed-in account's cookies.txt, a proxy |
| `YOUTUBE_PAUSE_SECONDS` | 5 | Least time between two downloads |
| `BLOCKED_PAUSE_SECONDS`, `BLOCKED_PAUSE_MAX_SECONDS` | 900, 14400 | No YouTube for this long after it refuses us, doubling |
| `IDLE_SECONDS`, `WORK_DIR` | 60, /tmp/lyrics-worker | |

The model server's own options (the models it loads, where it keeps them): `python -m lyrics_models --help`.
On NVIDIA, `ASR_GPU_MEMORY` (0.35) is vLLM's share of the GPU's memory; the model server takes the rest.

## When YouTube refuses the server

YouTube answers many servers with "Sign in to confirm you're not a bot". Run `python -m lyrics_worker check`
on the machine first: it searches and downloads one song, and exits 2 when YouTube refuses it.

The image already solves YouTube's JavaScript challenges (Deno) and gets it PO Tokens (the
`bgutil-ytdlp-pot-provider` plugin and its `pot-provider` server). If YouTube still refuses:

1. Export the cookies of a spare, signed-in Google account (YouTube may ban it) to `secrets/youtube-cookies.txt`
   and set `YOUTUBE_COOKIES=/secrets/youtube-cookies.txt`.
2. Or route YouTube through a residential proxy: `YOUTUBE_PROXY`.
3. Or run the worker on a home or office connection, which YouTube rarely refuses (it worked from one when
   this was built: search, YouTube Music lyrics and a download in 15 s).

While YouTube refuses the worker, songs go back to the queue without using an attempt (up to 10 times in a row
for one song; then it counts as a failed attempt), and the worker stops using YouTube for 15 minutes, then 30,
up to 4 hours; one song processed normally resets the pause.
A fallback that needs no YouTube (recording the songs from the stations' own streams) is not built yet.
