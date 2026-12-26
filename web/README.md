<p align="center">
  <img src="public/favicon/apple-touch-icon.png" alt="Radio Crestin logo" width="90" />
</p>

<h1 align="center">radiocrestin.ro</h1>

<p align="center">
  The website: every Romanian Christian radio station, the song on air, how many people listen,
  reviews and listening stats. Open it, tap a station, it plays.
</p>

<p align="center">
  <a href="https://www.radiocrestin.ro"><b>🌐 www.radiocrestin.ro</b></a>
</p>

<p align="center">
  <img src="docs/screenshots/desktop-light.jpg" alt="Home page on desktop" width="600" />
</p>

<p align="center">
  <img src="docs/screenshots/mobile-light.jpg" alt="Home page on a phone" width="190" />
  &nbsp;
  <img src="docs/screenshots/mobile-dark.jpg" alt="Home page on a phone, dark theme" width="190" />
  &nbsp;
  <img src="docs/screenshots/mobile-station.jpg" alt="A station's page with the player" width="190" />
</p>

## ✨ Features

- 📻 **Every station on one page**, each with the song on air and its listeners, refreshed live
- ▶️ **Plays in the browser**: HLS first, the station's own stream as fallback, and a player that follows
  you from page to page
- ⭐ **Reviews and ratings** for every station
- ❤️ **Favorites** and a "Pentru tine" sort that learns what you listen to
- 📊 **Listening stats** (`/statistici`) and the songs each station played recently
- 📣 **Announcements** managed from the backend admin, shown without layout shift
- 🌙 **Light and dark themes**, fast on any phone: a static site with small React islands
- 🔎 **Built for search**: one page per station, JSON-LD, sitemap and `llms.txt` generated at build

## 🛠️ Quick start

Needs **Node 24** (or newer) and npm.

```bash
cd web
npm ci
npm run dev        # http://localhost:3005, against the production API
```

| Command | What it does |
|---|---|
| `npm run dev` | Dev server on port 3005 |
| `npm test` | Unit tests (Vitest) |
| `npm run build` | The production build: station thumbnails, `llms.txt`, the site in `dist/client/` and the Worker in `dist/server/`, the sitemap of the built pages, then the source-map upload |
| `npx astro build` | Just the site, offline-friendly (what CI runs) |
| `npm run preview` | Serves the build (assets and Worker, in workerd) on port 3005; `npx wrangler dev` does the same on 8787 |
| `npm run deploy` | Builds and deploys the Worker by hand (Workers Builds normally does this) |

### Settings

All optional. Put them in your shell or in `web/.env`:

| Variable | Default | Use |
|---|---|---|
| `PUBLIC_API_BASE` | `https://api.radiocrestin.ro/api/v1` | Point the stations, metadata and reviews (and, unless set on their own, the announcements) at a local backend or mock: `http://localhost:8080/api/v1` |
| `PUBLIC_ANNOUNCEMENTS_API_BASE` | production API | Point announcements at a local backend: `http://localhost:8080/api/v1` |
| `PUBLIC_CONTACT_API_URL` | production API | Send the contact form to a local backend |
| `PUBLIC_PARTNER_PORTAL_URL` | `https://admin.radiocrestin.ro` | Where the old update links redirect: a local backend, `http://localhost:8080` |
| `PUBLIC_TURNSTILE_SITE_KEY` | empty (no captcha) | Cloudflare Turnstile on the contact form |
| `POSTHOG_API_KEY`, `POSTHOG_PROJECT_ID` | empty (skipped) | Upload source maps to PostHog during `npm run build` |

## 🗂️ Project structure

```
web/
├── src/
│   ├── pages/              Astro pages: home, [station_slug], statistici, contact, …
│   ├── layouts/            BaseLayout: head, Open Graph, JSON-LD
│   └── common/
│       ├── components/     React components (RadioApp is the home and station page island)
│       ├── services/       API calls (falls back to data/fallback-stations.json)
│       ├── store/          Zustand stores
│       └── utils/          SEO, announcements, helpers
├── public/                 Static files, icons
├── scripts/                Build-time generators: sitemap, llms.txt, thumbnails, source maps
└── docs/screenshots/       The images in this README
```

Conventions, SEO rules and how announcements work: [`CLAUDE.md`](CLAUDE.md).

## 🚀 Deploying

The site is a **Cloudflare Worker with static assets**, `radiocrestin-ro` ([`wrangler.jsonc`](wrangler.jsonc)): every
page but one is prerendered and served from Cloudflare's asset store and edge cache, free and unmetered. Only the
old update links (`/actualizare-radio/…`, `/actualizare-producator/…`, `assets.run_worker_first`) run Worker code,
which redirects them to the partner portal on the admin's address.

- **Workers Builds** builds and deploys it on every push to `main`, whatever folder it changes (root `web`,
  `npm run build`, then `npx wrangler deploy`), and uploads a preview version for every pull request.
- **Deploy hook:** the backend POSTs a Workers Builds deploy hook (`WEB_DEPLOY_HOOK_URL`, a secret in
  the private infrastructure repository) when stations or announcements change, so the site rebuilds with the new data.
- **Routing:** the route `www.radiocrestin.ro/*` sends the site's traffic to the Worker. The proxied `www` DNS
  record stays in the infrastructure repository; removing the route falls back to that record's origin.
- **Headers and redirects:** `public/_headers` (caching, security, CORS) and the generated `dist/client/_redirects`
  (permanent `/x` → `/x/`) apply to the assets; the agreement pages set their own headers.
- **Deploy by hand:** `npm run deploy` (builds, then `wrangler deploy`).
- **Releases:** the website shares the repository's one version; each release lists what changed in `web/`
  ([how to release](../README.md#-releases)).

Part of the [Radio Crestin monorepo](../README.md).
