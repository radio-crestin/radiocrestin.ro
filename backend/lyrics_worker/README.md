# Lyrics worker

Finds the songs the stations play on YouTube, gathers and checks their lyrics, transcribes the ones that are missing or wrong, times them on the recording, and stores it all through the backend.
Open it to run, deploy or tune the worker; the backend side is in `backend/api/superapp/apps/radio_crestin/services/song_recordings.py`.

## What it does

The steps for one song, and why, are in [`lyrics_worker/pipeline.py`](lyrics_worker/pipeline.py). In short:

| Step | With |
|---|---|
| Find the recording on YouTube Music and YouTube | `ytmusicapi`, `yt-dlp` |
| Check that the upload is the song (or that it is not a song at all), and that it names the song | Gemini Flash on OpenRouter (or Claude Haiku, Gemini directly), then `text.names_song` |
| An upload another song already has: this song is its duplicate, merged by the backend, and nothing more is spent | the backend (`recorded`, `services/song_variants.py`) |
| Download its audio and cover, keep its channel | `yt-dlp` |
| Lyrics from YouTube Music and LRCLIB (free); the video's description only when neither has the words sung | `ytmusicapi`, LRCLIB API, the small model |
| Transcribe the whole mix, each word with its time; compare each source with what is sung | MAI-Transcribe 2.5 on OpenRouter ([Transcription](#transcription)) |
| Our own lyrics when every source is missing or wrong | the transcript, tidied by the small model |
| Time the version the apps show (the next one only if that fails), on the recording | YouTube Music's times, or the words heard (`word_timing.py`) |
| Describe the song from 30 s of it and all of the above: its real title and artist, kind, language, genres, moods, themes, occasion, voices, instruments, tempo, Bible references, a one-line summary, and the backend's categories that fit | Gemini Flash, which hears the clip (`song_details.py`) |
| Fingerprint the recording, for live lyrics sync | Chromaprint (the pods' `chromaprint_stream.py`) |
| Publish our lyrics to LRCLIB where it had none that match | LRCLIB publish API |

The backend shows the best lyrics of a song: typed in the admin, then ours, then YouTube's; never LRCLIB's
(`services/song_lyrics_versions.py`, since 2026-12-12). Ours are the last resort: on 15 songs with YouTube Music's lyrics, ours
differed from them by a median 14% of words.

No GPU: OpenRouter transcribes, the small model answers, Chromaprint fingerprints on the CPU. The worker ran
its own models on a GPU until December 2026: [gpu-models-removed.md](gpu-models-removed.md).

### Transcription

Measured on 15 songs whose YouTube Music lyrics (written by people) are the reference, December 2026:

| Transcription | Words wrong (WER, median) | Lyrics' words heard | Words not in the lyrics | Time a song | Price a song |
|---|---|---|---|---|---|
| Qwen3-ASR 1.7B on the separated vocals (our GPU, before) | 66% | 73% | 43% | about 2 min of Mac GPU with the separation | our GPU |
| The same, tidied into lyrics by Gemini (ours, before) | 25% | 89% | 16% | + 8 s | + $0.0016 |
| MAI-Transcribe 2.5 on the whole mix (now) | 22% | 95% | 9% | 1 to 3 s | $0.0066 ($0.10 an hour of audio) |
| The same, tidied into lyrics by Gemini (ours, now) | 14% | 97% | 3% | + 8 s | + $0.0016 |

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
gives no word times, so it cannot time them. Also tried in December 2026: google/gemini-3.5-transcribe 26%
($0.0142), openai/gpt-4o-mini-transcribe 28% ($0.0042, no word times), microsoft/azure-llm-speech 35% ($0.0209),
mistralai/voxtral-small-transcribe-3-0 40% ($0.0139).

MAI bills by the second it is sent, so the worker sends the recording played faster (`ASR_SPEED`, pitch kept)
and scales the word times back. On the same songs, against YouTube Music's words and line times:

| `ASR_SPEED` | Words wrong (mean) | Songs worse by 10 points | Lines within 0.5 s | Price a song |
|---|---|---|---|---|
| 1 | 24.9% | - | 80% | $0.0058 |
| **1.5 (default)** | 24.6% | 0 | 83% | $0.0039 |
| 2 | 28.1% | 1 | 81% | $0.0029 |
| 2.5, 3 | 30.6%, 32.8% | 3, 5 | 79%, 77% | $0.0023, $0.0019 |

A cheaper transcriber for songs whose lyrics are found (only to check and time them) does not work: Whisper
Large V3 Turbo places 30% of lines within 0.5 s, Qwen3-ASR 42%.

Timing by the words heard against forced alignment on a GPU: the same YouTube Music lines timed both ways on
the 6 songs with YouTube Music's own times (same recording): the GPU (separated vocals + MMS) timed 232 of 244
lines, a median 0.21 s off, 83% within 0.5 s, 91% within 1 s; MAI's word times timed all 244, a median 0.20 s
off, 79% within 0.5 s, 86% within 1 s. Across the 43 songs the worker timed, the two agree within 0.5 s on 80%
of 1410 lines.

What a song costs (December 2026): the transcription $0.0039 (MAI-Transcribe 2.5 at 1.5x), the questions about
$0.001 and the description $0.0008, each job on the cheapest model that did it as well as the best: about $5.70
per 1000 songs found, $0.10 per 1000 not found, and seconds a song. How the models were chosen: [The models](#the-models).

| Job (`llm.JOBS`) | Model | Setting |
|---|---|---|
| `pick` the YouTube upload, or say it is not a song | z-ai/glm-5.3-flash:floor | `PICK_MODEL` |
| `copy` lyrics out of a video's description | z-ai/glm-5.3-flash:floor | `COPY_MODEL` |
| `arrange` found lyrics as the recording sings them | z-ai/glm-5.3-flash:floor | `ARRANGE_MODEL` |
| `tidy` the transcript into our lyrics, shown to listeners | google/gemini-3.8-flash:floor | `TIDY_MODEL` |
| `describe` the song from 20 s of it (also its real title) | google/gemini-3.8-flash:floor | `DESCRIBE_MODEL` (must hear) |
| `label` the shown lyrics' parts: verse, pre_chorus, chorus, bridge, intro, outro, spoken (valid on 12 of 12 songs) | z-ai/glm-5.3-flash:floor | `LABEL_MODEL` |

The transcript (text, language, each word's time, the model) goes back with the result and the backend keeps it
on the recording; a song run again that lands on the same upload, with the same model and language, reuses it
instead of paying to hear it again: a re-run costs about $0.0015 a song found instead of $0.0062.

### church-hub

church-hub (hub.radiocrestin.ro) holds Resurse Creștine's songs, 25,967 in December 2026. Its /songs page searches
a copy in the browser (no search endpoint), so the worker keeps the copy church-hub publishes for other programs,
an OpenSong ZIP on the `song-sources` GitHub release rebuilt daily, fetched again once a day (`church_hub.py`), and
finds the song by the words sung: on 36 Romanian songs stations played it found 25, 0.8-0.99 alike, where titles
found 10 (a hymnal's title is often its first line, and many songs share one). Its verses, people-written, are
the lyrics shown first (source `resurse_crestine`), arranged as sung and timed by the words MAI-Transcribe heard:
they beat a transcript tidied into lyrics, which is not written when they are found. The song links to their page,
`https://www.resursecrestine.ro/cantece/<number>/<slug>` (any slug opens it; `Songs.resurse_crestine_url`, linked
in the admin), as their source: their licence (CC BY-NC-SA) asks for that credit, so they never go to LRCLIB (only
ours do).

Each timed line keeps the time every one of its words was heard (`word_times` on the version: `[word, start, end]`,
null for a word not heard), and the recording keeps the whole transcript with each word's time
(`SongRecording.transcript`).

### The models

Measured in December 2026 on 52 songs stations played and 40 titles from prod: each question asked through the
worker's own code, scored against what is known (the upload the lyrics proved, published
lyrics, the census' rows that are not songs, titles prod has both with and without diacritics), and the
description against Claude Sonnet 5.5 and GPT-6.2 Sol, which agree with each other.

| Model | Romanian titles right | Picks acted on wrongly | Transcript tidied | Lyrics' spelling kept | $ per 1000 picks / arranged | s per question |
|---|---|---|---|---|---|---|
| google/gemini-3.8-flash:floor | 92.5% | 0 of 52 | **0.951** | 95% | 0.36 / 0.99 | 2-4 |
| z-ai/glm-5.3-flash:floor | 65% | **0** | 0.935 | 94% | **0.06 / 0.19** | 1-4 |
| openai/gpt-6-luna:floor | 92.5% | 1 song lost | 0.934 | 94% | 0.08 / 0.32 | 5-8 |
| google/gemini-3.1-flash-lite:floor | 92.5% | 1 (a promo) | 0.936 | 79% | 0.21 / 0.46 | 1-2 |
| deepseek/deepseek-v4.1-flash-1017:floor | 62.5% | 1 song lost | 0.936 | 99% | 0.14 / 0.98 | 4-27 |
| openai/gpt-6.2-sol (for reference) | 97.5% | - | - | - | - | - |

- Picking, copying and arranging write no Romanian of their own (they compare, or copy lines already written),
  so GLM 5.3 Flash does them as well as Gemini for a fifth to a sixth of the price; tidying writes the lyrics
  listeners read, and the description renames songs, so both stay with Gemini.

- Flex (`:floor`) halves Gemini's price and was no slower (2.0 s a pick either way).
- The description needs a model that hears: without lyrics, the text models (Claude, GPT, DeepSeek) say nothing
  of a song's mood or sound. Gemini 3.8 Flash keeps the main category Claude and GPT agree on in 22 of 23
  songs; 3.5 Flash Lite calls nearly everything "christian pop, gospel".
- Not usable: Gemini 2.5 Flash Lite (left titles unchanged), Mistral Large 4 (26 of 178 answers ran past the
  limit, 10 times the price), Qwen 3.7 Flash (no provider keeps to a JSON schema), Qwen 3.8 Omni Flash
  (answers in the wrong shape).
- Transcription: 16 models on the 16 songs with YouTube Music's lyrics; MAI-Transcribe 2.5 misses the fewest
  words (22%) and is the fastest (1.2 s); Gemini 3.5 Transcribe 26%, GPT-4o Mini Transcribe 28% (no word
  times), Azure LLM Speech 35% at $0.021, Whisper Large V3 43%.

The streaming pods' audio is matched against the fingerprint to time
synced lyrics on each station (`services/audio_sync.py`).

The queue: every 10 minutes the songs played this week join it, most played first. Admin > Song recordings
shows what the worker did with each, and sends songs back ("Process again", "Transcribe the lyrics again").

## Running it

The worker runs in Docker, on any machine: no GPU, no model server.

```bash
cp backend/.env.example backend/.env    # its lyrics worker lines: BACKEND_URL, LYRICS_WORKER_API_KEY, OPENROUTER_API_KEY
cd backend/lyrics_worker
docker compose --env-file ../.env up -d --build
docker compose --env-file ../.env run --rm lyrics-worker python -m lyrics_worker check   # OpenRouter and YouTube answer?
docker compose logs -f lyrics-worker
```

The backend needs `LYRICS_WORKER_API_KEY` set to the same value. When OpenRouter is out of credits, rate
limited or down, the song goes back to the queue untouched and the worker claims no song for a minute.

The worker reads its own settings from `backend/.env`, the backend's settings file (ignored by git), and
nothing else from it: the file also holds the backend's secrets. `docker-compose.yaml` passes only those
(`--env-file ../.env`), and a native run loads only those, under variables already set
(`config.WORKER_SETTINGS`). Keys go in the main checkout's file; new
worktrees get a copy (`.worktreeinclude` at the repository root), and an older worktree links to it:
`ln -sf <main checkout>/backend/.env backend/.env`.

The image is 707 MB: no PyTorch, a static `ffmpeg`, and Chromaprint built on its own FFT, whose fingerprints
are bit for bit the pods'.

Tests (no network), from this folder: `pip install requests`, then `python -m pytest -q tests`.

## Settings

Environment variables, in `backend/.env`; `backend/.env.example` has the usual ones.

| Variable | Default | |
|---|---|---|
| `BACKEND_URL`, `LYRICS_WORKER_API_KEY` | required | The backend and its key |
| `OPENROUTER_API_KEY` | required | OpenRouter: the transcription, and the small model's questions by default |
| `ASR_MODEL` | microsoft/mai-transcribe-2.5 | The transcription model OpenRouter serves; it must give word times ([Transcription](#transcription)) |
| `ASR_SPEED` | 1.5 | How many times faster the recording is sent to be transcribed, 1 to 2: a third less at 1.5, as accurate |
| `WORKER_NAME` | host name | How the backend's admin names this worker |
| `SONGS_IN_FLIGHT` | 6 | Songs in the works at once |
| `SEARCH_CONCURRENCY`, `DOWNLOAD_CONCURRENCY`, `LLM_CONCURRENCY`, `TRANSCRIPTION_CONCURRENCY` | 4, 2, 4, 4 | Songs in each network stage at once |
| `CPU_JOBS` | 2 | Songs fingerprinting or solving LRCLIB's proof of work at once |
| `LYRICS_LANGUAGES` | ro | `ro`, `en` or `ro,en`: songs in other languages get no lyrics of ours |
| `LLM_PROVIDER`, `LLM_MODEL` | openrouter, each job's ([What a song costs](#transcription)) | `LLM_MODEL` answers every job without its own setting below; `:floor` takes the cheapest provider, flex tiers included. Or `gemini`, gemini-3.8-flash (Google's own API, about 10% cheaper; a fixed model: the SDK calls API v1, which serves no `-latest` alias), or `anthropic`, claude-haiku-5-5; with `GEMINI_API_KEY` or `ANTHROPIC_API_KEY` |
| `PICK_MODEL`, `COPY_MODEL`, `ARRANGE_MODEL`, `TIDY_MODEL`, `DESCRIBE_MODEL`, `LABEL_MODEL` | the table above | One job's model; `DESCRIBE_MODEL` must take audio (Gemini) |
| `LLM_REASONING` | low | How much the models think before answering (OpenRouter's effort: none, minimal, low, medium, high) |
| `MIN_MATCH_CONFIDENCE` | 0.7 | How sure the small model must be that an upload is the song |
| `LYRICS_MATCH_THRESHOLD`, `LYRICS_MISMATCH_THRESHOLD` | 0.4, 0.2 | How alike (5-letter pieces, `text.similarity`) lyrics and the transcript are when they match, and under which they are another song; between, the lyrics stay shown but are not timed. Against MAI-Transcribe's transcripts a song's own lyrics score 0.78-0.99, another song's at most 0.157 |
| `LRCLIB_APP_ID`, `LRCLIB_API_KEY`, `LRCLIB_PUBLISH` | none, none, 1 | LRCLIB as our registered application; 0 publishes nothing |
| `YOUTUBE_POT_PROVIDER_URL` | the plugin's | The PO Token server (`pot-provider` in `docker-compose.yaml`) |
| `YOUTUBE_COOKIES`, `YOUTUBE_PROXY` | none | A signed-in account's cookies.txt, a proxy |
| `YOUTUBE_PAUSE_SECONDS` | 5 | Least time between two downloads |
| `BLOCKED_PAUSE_SECONDS`, `BLOCKED_PAUSE_MAX_SECONDS` | 900, 14400 | No YouTube for this long after it refuses us, doubling |
| `IDLE_SECONDS`, `WORK_DIR` | 60, /tmp/lyrics-worker | |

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
