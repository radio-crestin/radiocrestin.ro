<p align="center">
  <img src="../mobile/assets/icons/ic_logo_filled.png" alt="Radio Crestin logo" width="90" />
</p>

<h1 align="center">Radio Crestin backend</h1>

<p align="center">
  The API, the admin portal and the live streaming behind
  <a href="https://www.radiocrestin.ro">radiocrestin.ro</a> and the Radio Crestin app.
</p>

<p align="center">
  <img src="docs/screenshots/admin-stations-dark.jpg" alt="Admin portal: the stations list" width="420" />
  &nbsp;
  <img src="docs/screenshots/admin-station-edit.jpg" alt="Admin portal: editing a station" width="420" />
</p>

## ✨ What it does

- 📻 **Keeps the station list**: streams, logos, groups, descriptions, who may see a station
- 🎵 **Knows the song on air** on every station, by scraping each station's metadata (ID3, Icecast,
  Shoutcast, websites, RSS) with Celery workers, and keeps the history
- 🎧 **Counts listeners** and tracks each station's uptime
- 🎚️ **Re-streams every station as HLS**: one pod per station pulls the stream once and serves it to
  everyone, so a slow station server never stalls listeners
- ⭐ **Reviews, share links, announcements and push notifications** for the website and the app
- 🌐 **Serves it all** as GraphQL and REST at `api.radiocrestin.ro`, cached at the edge
- 🛠️ **Admin portal** (`admin.radiocrestin.ro`) for admins and station owners, built on Django Unfold

## ⚙️ How it works

```mermaid
flowchart LR
    S("📻 Station streams<br/>& websites")
    subgraph backend ["backend/"]
      W("⚙️ <b>workers</b> · Celery<br/>scrape song on air")
      A("🎙️ <b>api</b> · Django<br/>GraphQL · REST · admin")
      C("🎚️ <b>stream controller</b>")
      L("📡 <b>live streaming</b><br/>FFmpeg + NGINX, one per station")
    end
    DB[("🐘 PostgreSQL<br/>TimescaleDB")]
    R[("⚡ Redis")]
    CL("🌐 Website & 📱 app")

    S --> W --> DB
    S --> L
    C -- starts / stops --> L
    C -- station list --> A
    A <--> DB
    W <--> R
    A --> CL
    L -- HLS --> CL

    classDef ext fill:#2B2B2B,stroke:#555555,color:#FFFFFF
    classDef svc fill:#8F0133,stroke:#8F0133,color:#FFFFFF
    classDef data fill:#FCE4EC,stroke:#E91E63,color:#5A0A26
    classDef client fill:#E91E63,stroke:#E91E63,color:#FFFFFF
    class S ext
    class W,A,C,L svc
    class DB,R data
    class CL client
```

## 🛠️ Quick start

Needs **Docker** (Docker Desktop, OrbStack or Colima) and `make`.

```bash
cd backend
cp .env.example .env          # local defaults; works as is
make start-docker             # PostgreSQL, Redis, the API, workers, beat and streaming
make migrate
make createsuperuser          # then sign in at http://localhost:8080/portal/
```

| Command (from `backend/`) | What it does |
|---|---|
| `make start-docker` / `make stop-docker` | Start or stop the whole stack |
| `make web-logs`, `make worker-logs` | Follow the API's or the workers' logs |
| `make makemigrations`, `make migrate` | Create and apply database migrations |
| `make run-all-scrapers` (in `api/`) | Scrape every station's song once, to test scrapers |
| `make messages`, `make compilemessages` (in `api/`) | List the admin's texts left to translate; build its Romanian catalogues (`start-docker` and `manage.py runserver` build them too): [docs/admin-romanian.md](docs/admin-romanian.md) |
| `make dev-stream` | Run one station's live-streaming pod and open its dev player |
| `make dev-stream-test` | The same, then run the end-to-end HLS tests against it |

The local database starts empty: add stations in the admin portal, or ask the maintainers for a data
backup.

### Tests

One command runs every API test (Django's system check, `api/tests` and each app's Django tests in
`api/superapp/apps/*/tests`) against a throwaway PostgreSQL (TimescaleDB) container. It needs Python 3.14 with
the API's requirements, and Docker:

```bash
make test                                                  # from backend/
api/scripts/test.sh superapp.apps.radio_crestin.tests.test_forms   # only some Django tests
```

With `DATABASE_URL` set, `api/scripts/test.sh` uses that server instead of starting one (CI's service
container). Redis is optional: without `REDIS_BROKER_URL` the cache is in-process. CI runs the same script on
every pull request that touches `backend/`. The API's requirements, once:

```bash
cd api
for f in requirements.txt $(find superapp -name requirements.txt); do cat "$f"; echo; done > /tmp/api-requirements.txt
pip install -r /tmp/api-requirements.txt -c constraints.txt pytest
```

The streaming unit tests need no services:

```bash
cd streaming
pip install -r requirements.txt pytest
python -m pytest -q tests --ignore=tests/test_hls_stream.py --ignore=tests/test_segment_serving.py
```

The two ignored files test a running stream: `make dev-stream-test`.

### Dependencies and the shared apps

`api/constraints.txt` pins every Python package; `make lock` (in `api/`) moves them to the newest versions the
requirements allow and checks them with pip-audit. How to update the shared apps from superapp-labs, and the
rules their admin sets (Content Security Policy, POST-only actions, request body limits): [CLAUDE.md](CLAUDE.md#shared-apps-superapp-labs).

## 🗂️ Project structure

```
backend/
├── api/                    Django project: GraphQL + REST API, admin portal, Celery tasks
│   └── superapp/apps/      One folder per feature: radio_crestin (stations, songs, reviews,
│                           announcements), radio_crestin_scraping, graphql, admin_portal, backups, …
├── streaming/              Live HLS streaming
│   ├── controller.py       Starts and stops one live-streaming pod per station (Kubernetes API)
│   ├── live_streaming/     The pod's image: FFmpeg + NGINX, with a dev player
│   ├── station_listing.py  Lists the live streams at live.radiocrestin.ro; a station without one opens its website page
│   └── tests/
├── image_proxy/            cdn.radiocrestin.ro: resizes the images of our bucket, by path (its README)
├── station-thumbnails/     Original station artwork
├── docs/screenshots/       The images in this README
├── docker-compose.yaml     The local stack
└── Makefile                Everyday commands
```

Coding conventions (services, admins, i18n, file layout): [`CLAUDE.md`](CLAUDE.md) and
[`api/CONVENTIONS.md`](api/CONVENTIONS.md).

## 🚀 Deploying

Production runs on Kubernetes. Its configuration, secrets and deploy steps live in a private infrastructure
repository, not here: maintainers deploy from there.

**A new station's hosts must be allowed first.** Production reaches the internet only through an egress proxy:
a new station's stream, metadata and website hosts, and any new outside service the API calls, must be allowed
there. Until then its pod logs `input_relay: upstream unreachable`, the uptime check fails with
`Tunnel connection failed: 403 Forbidden`, and the apps show the station as unavailable.
Two services the API calls need it too: `www.resursecrestine.ro` (the verse of the day, the WhatsApp groups'
feed; until it is allowed, `sync-daily-verses` retries until 07:00 and the TVs keep a stand-in) and `lrclib.net`
(song lyrics, looked up only by hand with `fill_in_lyrics` since 2026-12-12 and never shown:
`services/song_lyrics_versions.py`; until it is allowed, a run stops at its first request and logs `LRCLIB unreachable`).

The image tag (`YYYY.MM.DD-N`) is the deploy's own counter. GitHub releases carry the repository's one version,
for every app at once: [how to release](../README.md#-releases).

Part of the [Radio Crestin monorepo](../README.md).
