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
| Lyrics from YouTube Music, the video's description, and LRCLIB | `ytmusicapi`, LRCLIB API, the small model |
| Separate the vocals, transcribe them, compare each source with what is sung | BS-RoFormer (`audio-separator`), Qwen3-ASR |
| Our own lyrics when every source is missing or wrong | the transcript, tidied by the small model |
| Time each version that matches, on the recording | YouTube Music's times, or MMS + CTC forced alignment |
| Fingerprint the recording, for live lyrics sync | Chromaprint (the pods' `chromaprint_stream.py`) |
| Publish our lyrics to LRCLIB where it had none that match | LRCLIB publish API |

The backend shows the best lyrics of a song: typed in the admin, then ours, then YouTube's, then LRCLIB's
(`services/song_lyrics_versions.py`). The streaming pods' audio is matched against the fingerprint to time
synced lyrics on each station (`services/audio_sync.py`).

The queue: every 10 minutes the songs played this week join it, most played first. Admin > Song recordings
shows what the worker did with each, and sends songs back ("Process again", "Transcribe the lyrics again").

## Running it

On a machine with an NVIDIA GPU (8 GB of video memory or more), Docker and the NVIDIA Container Toolkit:

```bash
cp backend/.env.example backend/.env    # its lyrics worker lines: BACKEND_URL, LYRICS_WORKER_API_KEY, the LLM key
cd backend/lyrics_worker
docker compose --env-file ../.env run --rm lyrics-worker python -m lyrics_worker check   # can YouTube be reached?
docker compose --env-file ../.env up -d --build
docker compose logs -f lyrics-worker
```

The backend needs `LYRICS_WORKER_API_KEY` set to the same value. The models (~8 GB) download on first use
into the `models` volume. Without a GPU the same image runs on the CPU, much slower: remove `deploy` from
`docker-compose.yaml`; the speech model then is Qwen3-ASR-0.6B instead of 1.7B.

Natively (development, any OS): Python 3.12, `ffmpeg`, `deno` and libchromaprint, then
`pip install torch -r requirements.txt` and `python -m lyrics_worker` with the settings below exported.
Against a local backend: `BACKEND_URL=http://localhost:8080`, `LYRICS_WORKER_API_KEY=dev-lyrics-worker-key`.

The worker reads its own settings from `backend/.env`, the backend's settings file (ignored by git), and
nothing else from it: the file also holds the backend's secrets. `docker-compose.yaml` passes only those
(`--env-file ../.env`), and a native run loads only those, under variables already set
(`config.WORKER_SETTINGS`). Keys go in the main checkout's file; new
worktrees get a copy (`.worktreeinclude` at the repository root), and an older worktree links to it:
`ln -sf <main checkout>/backend/.env backend/.env`.

Tests (no models, no network): `python -m pytest -q tests` from this folder.

## Settings

Environment variables, in `backend/.env`; `backend/.env.example` has the usual ones.

| Variable | Default | |
|---|---|---|
| `BACKEND_URL`, `LYRICS_WORKER_API_KEY` | required | The backend and its key |
| `WORKER_NAME` | host name | How the backend's admin names this worker |
| `SONGS_IN_FLIGHT` | 6 | Songs in the works at once |
| `SEARCH_CONCURRENCY`, `DOWNLOAD_CONCURRENCY`, `LLM_CONCURRENCY` | 4, 2, 4 | Songs in each network stage at once |
| `GPU_JOBS`, `CPU_JOBS` | 1, 2 | Songs on the GPU, and fingerprinting or LRCLIB's proof of work, at once. Each model serves one song at a time; with `GPU_JOBS=2` one song is separated while another is transcribed |
| `DEVICE` | auto | `cuda`, `cpu`, or `auto` (the GPU when there is one) |
| `LYRICS_LANGUAGES` | ro | `ro`, `en` or `ro,en`: songs in other languages get no lyrics of ours |
| `LLM_PROVIDER`, `LLM_MODEL` | anthropic, claude-haiku-5-5 | Or `gemini`, gemini-3.8-flash (a fixed model: the SDK calls API v1, which serves no `-latest` alias); with `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` |
| `MIN_MATCH_CONFIDENCE` | 0.7 | How sure the small model must be that an upload is the song |
| `LYRICS_MATCH_THRESHOLD`, `LYRICS_MISMATCH_THRESHOLD` | 0.15, 0.07 | How alike (5-letter pieces, `text.similarity`) lyrics and the transcript are when they match, and under which they are another song; between, the lyrics stay shown but are not timed |
| `MIN_ALIGNMENT_SCORE` | -4.0 | Line times aligned worse than this are not kept |
| `ASR_MODEL`, `ALIGN_MODEL`, `SEPARATOR_MODEL`, `SEPARATE_VOCALS` | see `config.py` | The models |
| `LRCLIB_APP_ID`, `LRCLIB_API_KEY`, `LRCLIB_PUBLISH` | none, none, 1 | LRCLIB as our registered application; 0 publishes nothing |
| `YOUTUBE_POT_PROVIDER_URL` | the plugin's | The PO Token server (`pot-provider` in `docker-compose.yaml`) |
| `YOUTUBE_COOKIES`, `YOUTUBE_PROXY` | none | A signed-in account's cookies.txt, a proxy |
| `YOUTUBE_PAUSE_SECONDS` | 5 | Least time between two downloads |
| `BLOCKED_PAUSE_SECONDS`, `BLOCKED_PAUSE_MAX_SECONDS` | 900, 14400 | No YouTube for this long after it refuses us, doubling |
| `IDLE_SECONDS`, `WORK_DIR`, `MODEL_DIR` | 60, /tmp/lyrics-worker, /models | |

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
