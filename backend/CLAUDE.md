# CLAUDE.md

Conventions for the backend (`backend/` of the radiocrestin.ro monorepo). Open it before changing the API,
the admin, the streaming service or a deploy. Setup and layout for people: [README.md](README.md).

## Project Overview

Radio Crestin Backend is a **Christian Radio Stations Directory** system providing:
- Radio station management and streaming
- HLS (HTTP Live Streaming) conversion service  
- Real-time metadata scraping from radio stations
- GraphQL API (Strawberry Django)
- Admin portal for station management
- Analytics and listener tracking

## Tech Stack

**Backend:** Django 6.0 with SuperApp architecture (shared apps from github.com/superapp-labs), PostgreSQL (TimescaleDB), Redis, Celery
**API:** Strawberry Django GraphQL
**Frontend:** Django Admin with django-unfold and admin_portal's theme (htmx, Alpine.js's CSP build), under a Content Security Policy
**Streaming:** FFmpeg + NGINX live HLS (`streaming/`), one pod per station, managed by a stream controller
**Infrastructure:** Docker, Kubernetes, S3-compatible storage

## Development Setup

```bash
# Quick setup, from backend/
cp .env.example .env
make start-docker
make migrate
make createsuperuser        # then open http://localhost:8080/portal/
```

## Essential Commands

### Docker Operations
```bash
make start-docker              # Start all services
make force-start-docker        # Force recreate containers
make stop-docker              # Stop all services
make destroy-docker           # Stop and remove volumes
make web-bash                 # Access Django container
make web-logs                 # View Django logs
make stream-controller-logs   # View the stream controller's logs
make live-streaming-logs      # View the local live-stream pod's logs
```

### Database Operations
```bash
make makemigrations           # Create new migrations
make migrate                  # Apply migrations
make createsuperuser          # Create admin user
make sync-prod-db-clean       # Sync production data locally (CAUTION)
```

### Development Tools
```bash
make run-all-scrapers         # Test metadata scraping functionality
make collectstatic            # Collect static files
```

### Testing and Quality
```bash
# What CI runs (.github/workflows/ci.yml); no services needed, Django falls back to SQLite
cd api && SECRET_KEY=dev python manage.py check && SECRET_KEY=dev python -m pytest -q tests
cd streaming && python -m pytest -q tests --ignore=tests/test_hls_stream.py --ignore=tests/test_segment_serving.py
cd lyrics_worker && python -m pytest -q tests   # needs requests
# The two ignored files test a running stream: make dev-stream-test (from backend/)
```

## Architecture

### Django SuperApp Structure
```
api/superapp/apps/
├── radio_crestin/           # Core models (stations, artists, songs)
├── radio_crestin_scraping/  # Metadata scraping system
├── admin_portal/            # Enhanced admin interface
├── authentication/         # User management with django-allauth
├── graphql/                # GraphQL schema & resolvers
├── tasks/                  # Celery background tasks
└── backups/                # Database backup functionality
```

### Key Services
- **Django Backend** (port 8080): Main application server + GraphQL API
- **PostgreSQL** (port 5432): TimescaleDB database
- **Redis** (port 6379): Caching and Celery message broker
- **Stream controller**: starts one live-streaming pod per station (`streaming/controller.py`)
- **Live streaming** (port 8085): FFmpeg + NGINX serving a station as HLS (`streaming/live_streaming/`)

## Coding Conventions

### Folders
- `api/`: the Django project (`superapp/apps/*`); its Docker build context
- `streaming/`: stream controller, live-streaming image, station listing; with unit tests in `streaming/tests`
- `image_proxy/`: cdn.radiocrestin.ro, which resizes images (Node + sharp); `npm test` inside it
- `lyrics_worker/`: the worker that finds songs on YouTube, gathers, checks, transcribes and times their
  lyrics (through OpenRouter: no GPU) and fingerprints their recordings for live sync; its own image, run apart
  ([lyrics_worker/README.md](lyrics_worker/README.md))
- `station-thumbnails/`: original station artwork

### Images
Every image the apps show is a file of our public bucket, served by the CDN by its path
(`utils/cdn_proxy.py`, `image_proxy/README.md`). A thumbnail from another site (a song cover, a playlist
item's picture) is copied into the bucket, compressed, within seconds of being named
(`services/thumbnail_copies.py`); never hand clients a remote image URL.

### File Organization (paths inside `api/`)
- **Admins**: `superapp/apps/<app_name>/admin/<model_name_slug>.py`
- **Models**: `superapp/apps/<app_name>/models/<model_name_slug>.py`  
- **Services**: `superapp/apps/<app_name>/services/<service_name>.py`
- **Tasks**: `superapp/apps/<app_name>/tasks/<task_name>.py`
- **Views**: `superapp/apps/<app_name>/views/<view_name>.py`
- **Signals**: `superapp/apps/<app_name>/signals/<model_name_slug>.py`

### Django Guidelines
- Follow PEP 8 compliance and Django best practices
- Use Django ORM, avoid raw SQL queries
- Use `django-unfold` with `SuperAppModelAdmin` for admin
- Register with `superapp_admin_site` from `superapp.apps.admin_portal.sites`
- Prefer `autocomplete_fields` for ForeignKey/ManyToMany relationships
- All user-facing strings must use Django i18n: `_('Text')`

### Services Pattern
- Keep services with just two operations: `upsert` and `delete`
- All database interactions should go through services layer
- Services handle business logic, views handle request/response

### Shared apps (superapp-labs)
`admin_portal`, `authentication`, `tasks`, `graphql`, `backups`, `health` and `api_docs` are copies of
github.com/superapp-labs templates (`.copier-answers.yml` says which version). Update one with
`django_superapp update superapp/apps/<app>` (pip install django_superapp), do every "Upgrade notes" step it
prints, and keep our edits small and generic: settings go in `superapp/settings.py`, backup types in
`backups/config/`, sidebar entries in `radio_crestin/settings.py`.
- **Dependencies**: `requirements.txt` files give ranges, `constraints.txt` the exact versions; `make lock` (in
  `api/`) recompiles it and runs pip-audit. Django stays on 6.0 until the shared apps support 6.1.
- **Migrations**: the shared apps ship theirs, except `backups` (`make makemigrations`). `run-migrations.sh`
  runs `adopt_authentication_migrations` before `migrate` (databases made by our old squashed 0001).

### Admin Integration
```python
# Example admin registration
from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

@admin.register(MyModel, site=superapp_admin_site)
class MyModelAdmin(SuperAppModelAdmin):
    list_display = ['slug', 'name', 'created_at']
    search_fields = ['name', 'slug']
    autocomplete_fields = ['related_field']
```

### Admin pages under the Content Security Policy
- Load nothing from another host: vendor a script or font into an app's `static/` (`manage.py check` fails,
  admin_portal.E003, on a template that loads from a CDN).
- No inline event handlers (`onclick=`); an inline `<script>` carries `nonce="{{ csp_nonce }}"`, or lives in a
  static file. Images may come from any https host (`SECURE_CSP["img-src"]` in `superapp/settings.py`).
- Unfold actions answer GET with a confirmation and act on POST; mark one whose GET only opens a page with
  `@shows_own_page` (`superapp.apps.admin_portal.post_actions`).
- A request without a session may send 64 KB: a public API path that takes more goes in
  `SUPERAPP_BODY_LIMITS["api"]` (`superapp/settings.py`).
- Staff sign in with a second factor; tests sign in with `force_login`.

### SuperApp Configuration
Each app configures itself in `settings.py`:
```python
def extend_superapp_settings(main_settings):
    main_settings['INSTALLED_APPS'] += ['superapp.apps.my_app']
    # Add navigation, middleware, etc.
```

## Agreements and station platforms
- Permission for what the apps carry (App Store guideline 5.2.3), from radio stations and from music producers
  (their songs, for the music on demand). Admin "Agreements" creates one per station (or a producer by hand) and
  emails its secret link: www.radiocrestin.ro/actualizare-radio/<slug>/<code>/ for a station,
  /actualizare-producator/<slug>/<code>/ for a producer (the code opens it; the slug only reads well). Each answer
  is kept unchanged as evidence (IP, browser, browser session, the confirmations' exact text); "Evidence for the
  App Store" prints them in English. Models `models/agreements.py`, API `views/agreements_api.py`
  (/api/v1/agreements/<code>/), each kind's confirmations, page and terms `services/agreement_terms.py`.
- The stations list sends them too (`admin/station_update_emails.py`): an "Update email" filter (not sent,
  waiting, updated, to review, no address), an "Email" button per station (its email ready to send, to open in a
  mail app or to copy, then count as sent), "Send one email with the links of the selected stations" (one owner's
  stations: one address, each station keeps its own link), and the station page's "Update page" link to copy.
- The page's API is public to whoever holds the link: it sends back only a station's public details
  (`PUBLIC_FIELDS`: name, site, public email, phone, WhatsApp, Facebook page, stream address), never the owner's
  or the representative's (names, addresses, emails, phones, tax ids); those fields start empty every time.
- An answer never changes the station by itself. One that changes its name, site, email, phones, Facebook page
  or logo flags the agreement "Changes to review"; the agreement's "Review changes" applies the ticked ones
  (`services/agreement_changes.py`; a station's one stream address, required, is only shown: changed by hand). A new logo comes from the
  page's editor as a square PNG, is decoded and saved again by Pillow (`services/agreement_artwork.py`), and is
  kept in private storage with the answer; `/api/v1/agreements/<code>/artwork/?v=current|pending` serves the
  current or the pending logo to the editor (with CORS, for its canvas).
- A station's public phone and WhatsApp (`Stations.phone`, `whatsapp`; optional, from its update page or the admin) are in
  /api/v1/stations and GraphQL, and its website page shows them; changing them rebuilds the website.
- `Stations.platforms` (in /api/v1/stations and GraphQL) is where a station shows; every app filters by its own
  key. We choose it per station (the station's admin, "Platforms"); `services/station_platforms.py` also leaves
  out a station that asked to be removed, and, until it accepts, the platforms in "Station Platforms" settings.
  A station that shows nowhere is left out of the public lists.

## Environment Configuration

- **`.env`**: Main environment configuration
- **`api/.env.local`**: Local overrides when running Django outside Docker (from `api/.env.local.example`)

## Testing Patterns

Test scraping functionality:
```bash
make run-all-scrapers
```

## Deployment

Production deploys from the private `bringes-infrastructure` repo (env `radio_crestin_production`, Fleet on
`prod-rke2`): build, CVE gate, tag bump, reconcile. Steps, and how to allow a new station's hosts through the
egress proxy: [README.md#-deploying](README.md#-deploying).

- **Namespace**: `radio-crestin-production`
- **Kubeconfig**: `bringes-infrastructure/environments/bringes_production/secrets/clusters/prod-rke2/kubeconfig.yaml`
- **Streamer pods** are managed by the stream controller (not Helm). To force env var updates, delete them
  (`kubectl delete deployments -n radio-crestin-production -l app=live-stream`); the controller recreates
  them within 60 seconds.

## Mobile Responsiveness

All frontend components should be mobile responsive using TailwindCSS classes and responsive design patterns.

## Important Notes

- **Commit frequently**: Make granular commits after each task completion
- **Services pattern**: Use only upsert/delete operations in services
- **SuperApp structure**: Follow the modular app architecture
- **Mobile first**: Ensure all UI components are responsive
- **i18n support**: Use Django translation for all user-facing text
- **Security**: Never commit secrets; use environment variables
