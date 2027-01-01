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
# What CI runs (.github/workflows/ci.yml). Every API test: system check, api/tests and the apps' Django
# tests, on a throwaway PostgreSQL container (Docker) unless DATABASE_URL is set; Redis optional
make test                                   # from backend/; or api/scripts/test.sh <django test labels>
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
- All user-facing strings must use Django i18n: `_('Text')`, in English. The admin shows them in Romanian, for
  everyone: after adding or changing texts, `make messages` (in `api/`) lists what to translate in
  `api/locale/ro/LC_MESSAGES/django.po`; the rules and the glossary: [docs/admin-romanian.md](docs/admin-romanian.md).
  Tests run in English; the public API keeps the client's language.

### Services Pattern
- Keep services with just two operations: `upsert` and `delete`
- All database interactions should go through services layer
- Services handle business logic, views handle request/response

### Shared apps (superapp-labs)
`admin_portal`, `authentication`, `tasks`, `graphql`, `backups`, `health` and `api_docs` are copies of
github.com/superapp-labs templates (`.copier-answers.yml` says which version). Update one with
`django_superapp update superapp/apps/<app>` (pip install django_superapp), do every "Upgrade notes" step it
prints, and keep our edits small and generic: settings go in `superapp/settings.py`, backup types in
`backups/config/`, sidebar entries in `radio_crestin/sidebar.py`.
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
- A second factor (passkey or authenticator app) is optional for staff (`SUPERAPP_SECOND_FACTOR_REQUIRED = False`
  in `superapp/settings.py`); tests sign in with `force_login`.

### The admin's Overview (/portal/)
- The home page is a dashboard of widgets (admin_portal's `ui/dashboard/`), shown through Unfold's
  `DASHBOARD_CALLBACK` (`views/overview.py`). Widgets: `radio_crestin/overview_widgets.py` (registered in `apps.py`; `radio_crestin/widgets/` is the partner form fields); their
  numbers, one aggregate query each and what each means: `services/overview.py`; which stations need attention:
  `services/station_health.py`; cache versions moved on save: `services/overview_cache.py`, `signals/overview_cache.py`.
- The now-playing history is kept 7 days (`NOW_PLAYING_HISTORY_RETENTION_DAYS`): widgets on it show older buckets as
  gaps. Longer listener and song numbers come from the daily roll-ups `station_listening_days` and
  `station_song_days` (`services/listening_days.py`). Listeners over time come from two sources, always shown apart
  and together: the stations' servers' counts (the history) and our own HLS listeners, recorded each minute
  (`hls_listener_minutes`, `services/hls_listeners.py`, kept as long as the history) and rolled up into the same days;
  the design is in `services/listening_days.py`'s docstring. The public API and the apps' "listeners" add our live
  sessions themselves and don't read these. Uptime keeps only each station's latest report, plus
  `status_since`, when its current state (up or down) began ("Down for 2 h · since 14:05"); an ordinary report is
  one UPDATE, a flip moves `status_since` and opens or closes the station's outage (`station_outages`, kept a year,
  recorded from its migration on). The Overview's and a partner's "Uptime" cards read it: `services/uptime.py`.

### The admin's sidebar
- `radio_crestin/sidebar.py`, in the order of staff's day: the daily entries first (no heading) with a count of what
  waits on them, then Content (weekly), then Administration (rarely); partners have their own (`PARTNER_PAGES`). A
  new list joins the entry it belongs to (a section tab, `ui_section`, or a page under it) rather than a new entry;
  the reachability test (`tests/test_admin_performance.py`) fails for a list nothing links to (a section's tabs and
  a record page's tables, `ui_related`, count as links). A station's own records (uptime, now playing and its
  history, streams, scrapers, playlist items, group memberships) have no entry: the Stations list (its tabs, columns
  to choose) and the station's page hold them, and their lists redirect there (`admin/station_display.py`
  `ListOnStationPage`); Station groups is the Stations section's second tab (`STATIONS_SECTION`), as
  Announcements' categories. A title must fit in Romanian (about 145 px of text, ~22 letters; check in the
  browser): one that doesn't gets the sidebar's own wording,
  `pgettext_lazy("sidebar", ...)` (sidebar.py's `SHORT_TITLES` for the shared apps' pages). A station's note for
  staff ("Disabled: plays AI-generated music") is its newest pinned record note (admin_portal's notes), in its page's
  header and the list's tip (`admin/station_notes.py`); never a station field, so it can't reach partners or the API.
- Users is the one place for people (`radio_crestin/admin/people.py`, which replaces the authentication app's user and
  invitation admins): an "Access" badge (Administrator, Staff, Partner or Producer, and a partner's login not invited
  yet or invited, as the owner's page says) and the views Staff, Partners and Invited; a person's page shows their
  invitations, email addresses, second factors and external accounts, a partner's its owner (the partners app's
  section, `SUPERAPP_USER_SECTIONS`). "Invite to the team" (superusers) makes a staff account without a password
  and mails the invitation; it and "Send invitation" check the day's emails first (`capped_backend.has_room`).

### SuperApp Configuration
Each app configures itself in `settings.py`:
```python
def extend_superapp_settings(main_settings):
    main_settings['INSTALLED_APPS'] += ['superapp.apps.my_app']
    # Add navigation, middleware, etc.
```

## Agreements, station owners and platforms
- Permission for what the apps carry (App Store guideline 5.2.3), from radio stations and from music producers
  (their songs, for the music on demand). Stations have **owners** (`StationOwner`, admin "Partners"): one
  owner, one agreement, one login for all its stations. **Partners work in the admin** (`/portal/`, app
  `partners`) with their own view: a partner sees only its pages (`PartnerModelAdmin` on proxy models,
  `partner_view`), the guard (`PartnerGuardMiddleware`) answers 403 to the rest, and the sidebar switches by role
  (`PARTNER_PAGES`). Never widen a staff admin for partners. Each agreement has its login from the invite
  (inactive, a link to the user on the owner's page); the mailed link (`www.radiocrestin.ro/<slug>/actualizare-date/<code>/`, forwarded to `/portal/acces/<code>/`) is a
  sign-up form, once: the partner's own address and password; then, in the sign-in card, the partner names the owner and its representative, accepts the terms, and a
  station owner reviews each of its stations in My stations. How it works:
  [docs/partner-portal.md](docs/partner-portal.md); the owners, agreements and what
  an answer does: [docs/station-owner-agreements.md](docs/station-owner-agreements.md). Each answer is kept
  unchanged as evidence (IP, browser, browser session, the confirmations' exact text, each station's details);
  "Evidence for the App Store" prints them in English. Terms have versions (admin "Terms"): publishing one emails
  the partners, and it counts as accepted 30 days later unless they delete their account (no rejecting: "Delete
  account" in My account); every decision is kept. Models `models/station_owners.py`, `models/agreements.py`,
  `partners/models/`; each kind's first confirmations `services/agreement_terms.py`.
- Update emails go to owners (`admin/update_emails.py`): a station's "Update email" action (its owner's, listing
  all the owner's stations; a station without an owner gets one, with the stations that share its email), the
  stations list's "Update email" filter, "Send the update email to their owners" and "Same owner" (put the
  selected stations under one owner), and the owner's own page. Sending counts for the owner, so for every one of
  its stations.
- The agreements' API (`views/agreements_api.py`, the website's old page) still answers this release, deprecated:
  it sends back only public details, never the owner's legal details or the representative's.
- An answer never changes a station by itself. Changes to a station's name, site, contacts, Facebook page, logo,
  description, its button or RSS feed (the last three from the partner portal only),
  or to the owner's public contacts, flag the agreement "Changes to review"; "Review changes" applies the ticked
  ones (`services/agreement_changes.py`; a station's stream address, required, is only shown: changed by hand). The
  owner's legal details and representative go into the owner at once. A station to add becomes a "New station"
  contact message linked to the owner. A new logo is decoded and saved again by Pillow
  (`services/agreement_artwork.py`), and is kept in private storage with the answer.
- A station's public email, phone and WhatsApp (`Stations.email`, `phone`, `whatsapp`) are its own; empty, the
  owner's (`StationOwner.public_email`, `phone`, `whatsapp`) show instead, in /api/v1/stations and GraphQL (same
  fields) and on its website page; changing either rebuilds the website. Who owns a station is never in the API.
- `Stations.platforms` (in /api/v1/stations and GraphQL) is where a station shows; every app filters by its own
  key. We choose it per station (the station's admin, "Platforms"); `services/station_platforms.py` also leaves
  out a station whose owner asked to be removed, and, until its owner accepts, the platforms ticked in
  Configuration › Station platforms (one settings page, `admin/station_platform_settings.py`, with how many stations
  wait now; a waiting station's page says where it waits). A station that shows nowhere is left out of the public
  lists. Metadata scraper categories are code only: no admin pages, the scrapers' select keeps them.
- The website's old links (`/actualizare-radio/<slug>/<code>/`, `/actualizare-producator/…`) redirect to the
  access page (`web/src/common/utils/partnerPortal.ts`).
- Reviews (`Reviews`, admin "Reviews"): a station's owner reads them and replies in its own "Reviews" in the admin
  (partners `PartnerReview`); the reply is public (`station_reply`, `station_reply_at` in every review the API
  serves, null once staff hide it), and the reviewer's optional `email` is private (never served or exported; only
  to email them the reply, with a stop link). Owners get an email per new written review (20 a day at most, a
  switch in "My account"). A review's page is one conversation, the same for staff and the owner (card, reply band,
  rail: `radio_crestin/admin/review_page.py`). How it works:
  [docs/partner-portal.md#reviews-and-the-stations-reply](docs/partner-portal.md#reviews-and-the-stations-reply).
- A station owner's articles (`Posts`, from its RSS feeds or its own) and announcements (`Announcement.owner`, inside
  its stations only) are its "Articles" and "Announcements" in the admin: saving sends a version (`ContentChange`)
  that listeners see only once staff approve it in Partners › "De aprobat"; the team gets an email per version
  waiting, the owner one per decision; an approved article is never overwritten by the feed. How it works:
  [docs/partner-portal.md#articles-and-announcements-live-once-approved](docs/partner-portal.md#articles-and-announcements-live-once-approved).
- An announcement's notification can be an A/B test: variants (`AnnouncementPushVariant`) go to an even, random split
  of a share of the phones, and the best open rate, or the one staff pick, to the rest; each phone once. How it works:
  [docs/push-ab-tests.md](docs/push-ab-tests.md).
- A station owner's home in the admin is its own dashboard (partners `dashboard_widgets.py`: listeners, listening
  hours, busiest hours, most played songs) and "Songs" lists what its stations played with plays, listeners and
  reviews (`admin/partner_songs.py`); aggregates only, from the daily roll-ups. How they count:
  [docs/partner-portal.md#numbers-the-home-page-and-songs-in-the-admin](docs/partner-portal.md#numbers-the-home-page-and-songs-in-the-admin).
- At most 200 emails a day leave the backend, every email counted; notifications stop at 150, the rest is kept for
  sign-in and password emails (`radio_crestin/mail/`, `EMAIL_DAILY_LIMIT`, `EMAIL_DAILY_NOTIFICATION_LIMIT`). An
  account email sent outside allauth carries the `X-Radio-Crestin-Mail: account` header (`capped_backend.ACCOUNT_HEADER`).

## Environment Configuration

- **`.env`**: Main environment configuration
- **`api/.env.local`**: Local overrides when running Django outside Docker (from `api/.env.local.example`)

## Testing Patterns

Test scraping functionality:
```bash
make run-all-scrapers
```

## Deployment

Production deploys from a private infrastructure repository (Kubernetes); the steps (build, CVE gate, tag bump,
rollout) and how to allow a new station's hosts through the egress proxy are kept there, not here. What this
repository needs to know: [README.md#-deploying](README.md#-deploying).

- **Streamer pods** are managed by the stream controller (not Helm). To force env var updates, delete their
  Deployments (label `app=live-stream`); the controller recreates them within 60 seconds.

## Mobile Responsiveness

All frontend components should be mobile responsive using TailwindCSS classes and responsive design patterns.

## Important Notes

- **Commit frequently**: Make granular commits after each task completion
- **Services pattern**: Use only upsert/delete operations in services
- **SuperApp structure**: Follow the modular app architecture
- **Mobile first**: Ensure all UI components are responsive
- **i18n support**: Use Django translation for all user-facing text
- **Security**: Never commit secrets; use environment variables
