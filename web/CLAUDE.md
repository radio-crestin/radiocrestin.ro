# radiocrestin.ro

## Dev Server
- Port: **3005** (`npm run dev` runs on http://localhost:3005)
- Started by an agent, `astro dev` goes to the background and logs to `.astro/dev.log`; `ASTRO_DEV_BACKGROUND=1` keeps it in the foreground

## Design
- A page with a form (the contact pages): layout, parts and wording in [`docs/design.md`](docs/design.md).

## Stack
- Astro 7 (static output) with React islands (`client:load`); `@astrojs/cloudflare` runs the few pages that set `export const prerender = false` (only the old update links, which redirect to the partner portal) on demand
- TypeScript, SCSS Modules, Zustand
- Hosting: the Cloudflare Worker `radiocrestin-ro` (`wrangler.jsonc`). `astro build` writes the static site to `dist/client/` and the Worker, with the config `wrangler deploy` uses, to `dist/server/` (`.wrangler/deploy/config.json` points wrangler there). Every request is a static asset (free, no Worker invocation) except the paths in `assets.run_worker_first`: a shared song's link and the old update links, which `worker/index.ts` answers. Serves directory-format URLs; `scripts/generate-trailing-slash-redirects.cjs` writes `dist/client/_redirects` so `/x` 308-redirects to `/x/`. `public/_headers` covers only the assets: a page rendered on the Worker sets its own headers. Build-time code (Node APIs, esbuild, the announcements fetch) must never run on the Worker: import it lazily from shared layouts (see `BaseLayout`'s `announcements`) and keep clocks out of module scope (a Worker's stands at 1970 there)
- API: https://api.radiocrestin.ro/api/v1/stations

## Songs on YouTube
- Every song's YouTube button (player menu, header title, history, shared song) goes through `songYoutubeLink`
  (`utils/songShare.ts`): the song's own video when the API sends `youtube_url`, else a search for "title artist".

## Project Structure
- `src/pages/` — Astro pages (thin shells; SEO objects + JSON-LD in frontmatter). JSON-LD with text from the API
  (reviews are public input) goes through `jsonLd()` (`utils/seo.ts`), never a bare `JSON.stringify` in `set:html`
- `src/layouts/BaseLayout.astro` — global head: meta, Open Graph, canonical, Organization/WebSite JSON-LD
- `src/common/components/` — React components (`RadioApp`, `StatisticiApp`, etc. are page islands)
- `src/common/utils/seo.ts` — per-page SEO objects; canonical URLs use trailing slash
- `src/common/models/` — TypeScript interfaces
- `src/common/services/` — API calls (a build without the API uses `src/common/data/fallback-stations.json`)
- `src/common/store/` — Zustand stores
- `public/icons/` — SVG icon components
- `scripts/` — build-time generators (sitemap, llms.txt, station thumbnails, `/.well-known/apple-app-site-association`)

## App links
- Android: `public/.well-known/assetlinks.json`. iOS: `scripts/generate-apple-app-site-association.cjs` writes `dist/client/.well-known/apple-app-site-association` after `astro build` (served as JSON by `public/_headers`). It keeps the components of `public/.well-known/apple-app-site-association` (a playlist item's `?item=` link, the Apple TV's QR code) and adds only what the app opens itself, `/story/<slug>/` and the built stations' own pages `/<slug>/` (directories with a `recent-songs/` page), so the site's own pages and a station's subpages (a shared song, the mailed update form, a new review) stay in the browser. App ID: Team `2KNY2RZVGC` + bundle `com.radiocrestinsoftware.radioApp`.
- The offer of our app at the top of every page (`utils/appBar.ts`, put in by `BaseLayout`): on iPhone and iPad Safari's own banner (the `apple-itunes-app` tag), on Android a bar of ours (`layouts/AndroidAppBar.astro`), as Android's browsers have no tag that also opens an installed app. Both open `radiocrestin://<station>` or `radiocrestin://story/<slug>` for the page they are on; a page that shows something else the app can open passes `appPlace`, and what changes without loading a page calls `setAppPlace`. On a page whose header is the winter night (`winterNight`) the bar has the sky's colour. Once closed, the bar stays away (`localStorage` `app-bar-closed`).

## SEO conventions
- All internal URLs use the trailing-slash form (`/radio-gosen/`) to match host redirects
- The sitemap (`scripts/generate-sitemap.cjs`, into `dist/client/` after `astro build`) lists the built pages that are
  indexable and canonical to themselves, so a new page gets in by itself (its priority: `PAGE_HINTS`); the dated old versions of the terms are left out
- `public/station-thumbnails/` is a gitignored build artifact. The Cloudflare build command must be `npm run build`,
  not `astro build`, which writes neither the thumbnails nor the sitemap
- Station subpages (`/recent-songs`, `/reviews`, `/adauga-recenzie`) are modal deep-links
  excluded from the sitemap; `/recent-songs` canonicalizes to the station root, while
  `/reviews` (own "Recenzii …" title, `seoStationReviews`) and `adauga-recenzie` are noindexed

## Page weight
- The browser lays out the whole page again after a tap, so its size decides how fast every tap feels (INP).
- Reviews only ever grow: the page's HTML, its JSON-LD and the reviews modal show the newest 24; 24 more come with a button on
  the page, and with scrolling in the modal (`Reviews/reviewPages.ts`). Never render the whole list.
- PostHog's recorder serializes the whole page. `utils/replaySampling.ts` decides who is recorded before it loads, with
  posthog-js's own sampling, so the sample rate set in PostHog still applies. Its tests run the installed posthog-js: when
  they fail after an upgrade, its sampling or its use of the flag changed.

## Analytics
- The site, the stream servers and the API share one PostHog project with 1,000,000 events a month; past that PostHog
  drops every event until the month ends. Before adding an event, weigh how often it fires.
- Autocapture is off (`utils/events.ts`, not named after PostHog on purpose, see its top): most of it repeated our own
  events. An action worth knowing gets its own event there.
- Nothing goes out twice (`utils/analyticsHistory.ts`): `station_opened` once per station per visit, person
  properties only when one changed. Listening under 10 s is not reported (`utils/listeningSession.ts`), as in the app.
- A playback error goes out once per page load (`utils/playbackErrors.ts`); each time the player gives up is a
  `station_unreachable`.
- `listening_stopped` with reason `stop` says what stopped it in `stopped_by` (`StoppedBy` in `store/usePlaybackState.ts`):
  a new place that stops the player for any other reason than the listener's own tap passes it to `setPlaybackState`.

## Partner links and station platforms
- Station owners and music producers update their details in the partner portal, on the admin's address
  (`https://admin.radiocrestin.ro/parteneri/`, backend app `partners`; [`backend/docs/partner-portal.md`](../backend/docs/partner-portal.md)).
  The request email shows a station's `/<slug>/actualizare-date` and links `/<slug>/actualizare-date/<code>/`
  (`pages/[station_slug]/actualizare-date/[...code].astro`); the links mailed before it, `/actualizare-radio/<slug>/<code>/`
  and `/actualizare-producator/<slug>/<code>/` (or `?cod=<code>`), still work. The Worker answers them all
  (`assets.run_worker_first`, `pages/actualizare-*/[...path].astro`)
  with a 302 to the portal's access page for the code, `private, no-store`, `noindex`, `no-referrer`
  (`utils/partnerPortal.ts`; no code: the portal's sign-in). `PUBLIC_PARTNER_PORTAL_URL` (build time) points them at a
  local backend.
- The full terms are `/termeni-statii/` and `/termeni-producatori/`; the portal shows and records their versions
  (admin "Terms"). Changing terms: copy that page to `<page>/<old version>/` first, edit it, then add and publish the
  version in the admin.
- A station's public `phone` and `whatsapp`, when given, show beside Site and Facebook in its header, and the phone in its
  JSON-LD `telephone`. `utils/stationContacts.ts` makes the `tel:` and `wa.me` links (a Romanian number written from home,
  "07…", gets 40); `toIslandStations` passes them only when filled.
- Stations carry `platforms`; the site shows only those with `"web"` (`isShownOnWeb` in `services/getStations.ts`).

## Live metadata
- `startStationsPolling` (`hooks/useUpdateStationsMetadata.ts`) asks for the whole list at load and every 5 minutes, and every
  10 s for the metadata that changed since the last answer. The API looks back only 60 s from that moment, so it moves only
  on an answer, to the time of the request.
- A failed request changes nothing on the page (never swap in the bundled list) and is asked again: the list after 2, 5, 10, 30
  and 60 s, then only with the 5-minute refresh; the changes with the next poll, which never stops; both at once when the
  connection or the tab comes back. A service that fails returns null, never an empty list, which means
  "nothing changed". The song history asks twice more, then shows a button.

## Statistics page
- `/statistici/` (`StatisticiApp`, `components/Statistics/`) needs nothing of its own from the API. The listeners, songs
  and reviews are the stations' live metadata. The hours of yesterday and today are `/stations-metadata?timestamp=<hour>`
  (`days.ts`): the API keeps about 4 days, answers with what plays now for an older moment, and past answers hold only
  the listeners the stations' servers report, never ours; so the dial's "now" stands at those too, not at the big number.
  Yesterday's songs are the histories of the 20 most listened stations (`songs.ts`), loaded when the visitor comes near.
- The header's map (`CrowdMap.tsx`) has one dot for every listener, in rings around their station's logo. `gathering.ts` is
  its geometry: the largest dots with which everyone fits (packed from the middle, then grown to the edges), small
  stations gathered in one group ("+21"). The stations keep
  their places while the numbers change; only a new size of the map, or a station that outgrows its rings, arranges it
  again. `drawCrowds.ts` paints the dots on a canvas, which reads its colours from the CSS variables below; logos and names
  are HTML. The map is `aria-hidden`: the table below has the same as text.
- Colour, everywhere on the page: amber (`--ours`) listens through Radio Creștin, grey (`--direct`) directly from the
  station. The hours of the day hold only the second kind, so the dial (`HoursDial.tsx`, a `role="slider"` read with the
  mouse, a finger or the arrow keys) uses neither.

## Server maintenance
- During a planned maintenance Cloudflare answers every GET to the API and the HLS hosts with a 404 whose JSON has
  `error: "maintenance"` (or `errors[].extensions.maintenance`); POST and OPTIONS get a bare 405, so only a plain GET
  can tell. `services/maintenance.ts` reads that body, and only that body: a network failure, a timeout or a 5xx is
  an ordinary outage. Every API call that meets it reports it (`onMaintenance`).
- Maintenance mode is `ctx.maintenance`, set by `useUpdateStationsMetadata`: a notification (`MaintenanceNotice`,
  above the player, or in its place without one) with the site's own text (`utils/maintenanceNotice.ts`; the API's
  says the stations are down while they play) and a close button that hides it for the rest of that maintenance in
  the tab (sessionStorage); the stations on the page stay, without song, listeners or "offline" markers
  (`withoutLiveMetadata`, the build's shape); reviews, the song history and every star rating or review count (station
  rows, header, the app's rating in the download banner) are hidden; the 10 s metadata poll stops and the station
  list is asked again once a minute. Its first normal answer ends it and brings all of that back.
- The player (`utils/playerStreams.ts`) starts no station on HLS during maintenance, and the first play after it
  starts or ends picks the stream again. Any HLS answer with the maintenance body, and any failure to load the
  playlist before one was parsed, goes to the next stream type at once (only the start variant's plain 404 still
  falls back to `index.m3u8`).
- The player tries 20 times, at least 240 ms apart (under 5 s in all when the servers refuse at once), then stops with a
  message. It gets the tries back when Play is pressed, when the station changes, when the connection returns and after
  15 s of sound (`createSoundMeter`), never just because sound started: a stream that keeps dropping would be retried
  forever. One failed load spends one try, however many events report it. Chrome pauses the audio element itself when a
  stream fails or ends: that is not the listener's pause (`onPause`).
- A plain-http stream plays in its own window on the https site, which browsers open only inside a click
  (`utils/httpStreamPopup.ts`): the play and station-pick handlers open it themselves; when it can't open (reached
  after an HLS failure, or no click), the player shows a button that opens it.
- A build during maintenance works: the announcements read takes the maintenance answer as an empty list, and
  `getStations` hands every page with the player the maintenance, so they render in it (notice from first paint,
  bundled stations, no reviews); the client clears it at the API's first normal answer.
- Try it against a mock: build or run with `PUBLIC_API_BASE=http://localhost:<port>/api/v1`.

## Winter
- From December to February (the visitor's clock, `data-season="winter"` set in `BaseLayout`'s `<head>`) the home and station
  headers are a snowy hill in a very dark blue night: `components/Winter/`. The
  owner chose it over warm colours: only the windows are warm; no nativity figures. It is a night on the light
  theme too: `data-winter-night` on both headers gives them the dark theme's variables (`public/styles/base.scss`), so a
  colour written for `[data-theme="light"]` inside a header needs its winter exception.
- What stands still is CSS and SVG, there at first paint and loaded only in winter. What moves (snow, smoke,
  the small stars) is a lazy chunk that draws in a worker (`scene.worker.ts`), so it never holds up a tap. Where the cabins stand is in `hill.svg` and in the worker: change them together.
- The snow (`snow.ts`) is gentle and slow, none lies on the buttons, and there are no people, sleds or big star: the owner had them removed, and
  the colours made darker, twice.
- It must stay cheap, as people listen for hours: the header-sized canvas is coarse and drawn 10 times a
  second, only while the header is in view and the tab visible, a still picture for reduced motion, no
  `backdrop-filter` over it, no DOM changes per frame (PostHog's recorder would send them). Keep it off the player: there
  it was in the listener's eyes all the time.
- The button in the header's bottom right corner pauses it (`winter-paused` in localStorage, until pressed again), and the
  live dot's ping with it.
  Flakes are fainter behind `data-snow-quiet` (the text).

## Announcements
- Home card (above "Stații favorite:" on the home and station pages, in the favourites column; top of the FAQ and Descarcă content) + `#anunt/<slug>` page dialog + station bells/sheet (header and player): `src/common/components/Announcements/`; contract in the backend repo's announcements SPEC. The card's code is a lazy chunk (`lazy.tsx`, loaded by `gate.ts`) that hydrates the server markup. On a station's pages its own announcements lead the card, in a fixed order, instead of sitting behind its bell (`stationFirst` in `utils/announcements.ts`). Picking a station, the player's previous / next and Back change the station without a page load, so the radio pages (`RadioApp`) carry every station's announcements (`getRadioBuildSnapshot`) and the card follows the selected station, deciding again (and rotating on) as a new load would.
- No layout shift: pages fetch the list at build (`services/announcementsBuild.ts`, 2 s timeout) and server-render every item; the inline script from `utils/announcementsPrepaintScript.ts` (BaseLayout `<head>`) hides what this visitor must not see before first paint; `AnnouncementsProvider` adopts the same result after hydration. Eligibility lives in one place: `utils/announcementsPrepaint.ts`.
- Order: the API's (admin drag and drop, `position`); never re-sort. Each visit shows that order rotated to the rotation's start item (`rotateFrom`), paging stops at both ends. `settings.autoplay_seconds` > 0 turns on auto-advance (`useAutoplay.ts`) and the `.ann-stack` layout: every slide in one grid cell, so the card has the tallest slide's height from first paint.
- "Ascunde" on the home card hides that announcement for good and closes the card until the next page load (`closeCard` in `view.ts`; another station isn't a load), which starts on the one after it. In a station's sheet it only takes that one out.
- Clicks: `target` is `card`, `button` or `link` (a link in the description, e.g. "Donează"; PostHog also gets `link_url`).
- After load the fresh, CDN-cached list is stored in `announcements-feed` (removals apply on the next load; additions come with the next deploy). Local history (dismissed, impressions, clicks and reminder impressions for the hide rules, rotation, seen, country) is in `store/useAnnouncementsStore.ts`.
- Hide rules after clicks (`hide_after_clicks`, `impressions_after_click`, `hide_click_target`): semantics in `backend/docs/announcement-hide-rules.md`; the tests run its shared cases (`utils/announcementHideRules.test.ts`). Absent fields change nothing.
- Waits (`count_on`, `count_station_slugs`, `show_after`, `show_again_times`, `show_again_after`): the pre-paint hides one still waiting (`w`: not `started`, `waited < show_after`) and lets a hidden one through when it comes back. Per slug the store keeps `started`, `returns` and `waited` (`count_on` events while it waits; they don't count while it shows). The events: the visit (`countVisit`, counted in `view.ts` once per decision: page load, or a station change in `RadioApp`, decided as a new load would), another announcement's impression (`countImpression` with the list) and a playback (`RadioPlayer` → `playbacks.ts`, once per station started; kept in `announcements-playbacks` until the announcements code counts them). The tests replay the cases file's `show_again_cases` and `timelines`.
- Share action (`button.action.type: share`, optional `url` and `share_text`): `share.ts`, the Web Share API, else the link copied with an `.ann-notice` "Linkul a fost copiat".
- To develop against a local backend or mock, build/run with `PUBLIC_ANNOUNCEMENTS_API_BASE=http://localhost:8080/api/v1 npm run dev`. `?anunturi-preview=<token>` shows unpublished announcements.
