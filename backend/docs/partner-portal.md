# The partner portal

Where station owners and music producers sign in, accept our terms and keep their details current:
`https://admin.radiocrestin.ro/parteneri/`, the same Django as the staff admin (`/portal/`), its own small set of
pages in Romanian (app `superapp/apps/partners/`). Open it before changing the portal, the terms' versions, or
what staff see of a partner. The owners, agreements and answers it writes: [station-owner-agreements.md](station-owner-agreements.md).

## Who has a login

- **`PartnerAccount`** (`partner_accounts`): one login (`authentication.User`, never staff, its email verified)
  for one `Agreement`: a station owner's (all its stations) or a music producer's. The login's email is the
  owner's `email` (a producer's `send_to`); none, or one another account already uses: no login, and the link
  page says to write to us.
- Staff never use the portal: signed in as staff, `/parteneri/` sends them to the admin, and a partner never
  reaches `/portal/` (not staff).

## The link: `/parteneri/acces/<code>/`

The request email (`radio_crestin/agreements/request_email_*.txt`) links here. `Agreement.code` is the secret.
- No login yet: "Setați parola" (the email shown, read-only; the password twice, Django's validators). Saving
  makes the login and signs the partner in.
- A login exists: the sign-in page with the email filled in. The code never signs anyone in after the first time,
  so a forwarded link can't take the account over.
- Terms rejected: "Ați respins termenii" (the login was deleted), and no new login, until the team invites it again:
  a request email sent (or counted as sent) after the rejection (`terms.rejected_since_invited`). Rejecting gave
  the agreement a new code, so only that email's link works.
- Staff opening it ("Open its link" on the agreement) see where the login stands, never the form; it doesn't
  count as opened.
- Rate limits per IP: 60 requests an hour, and the agreements' API's limit of 20 wrong codes an hour (shared, so
  guessing here or there counts once). Responses are `no-store` with `Referrer-Policy: same-origin` (not
  `no-referrer`: the browser would post `Origin: null` and the CSRF check would refuse the form).
- "New secret link" (admin) changes the code: the old link stops at once; the login stays.
- The website's old links, `/actualizare-radio/<slug>/<code>/` and `/actualizare-producator/<slug>/<code>/`,
  redirect here (`web/src/common/utils/partnerPortal.ts`).

Sign in, sign out and the forgotten password are allauth's (its lockouts, rate limits, session limits) in the
portal's look: `partners/adapters.py` (`ACCOUNT_ADAPTER`) sends a partner home after signing in and mails a
partner Romanian emails (`templates/partners/emails/`) with portal links.

## Onboarding, in order, can't be skipped

1. The password (the link above).
2. The terms: the current version's confirmations, each ticked (`TermsDecision`, explicit).
3. The owner (stations only): individual, company or organisation, with its legal details; a company or an
   organisation names its legal representative (name, role, email, phone); an individual is its own
   (role "Titular", the login's email). Saved into the owner (`apply_legal_details`) and recorded as an
   `AgreementAnswer` (evidence), with the signer's copy of the email.

Every page sends the partner to the first step not done (`services/onboarding.py`); they resume where they
stopped. Then the home page.

## The home page and the rest

- A station owner: "Ascultători" (now, on average and listening hours over 7 days; "Statistici" below), a card per
  station (logo, name, where it shows), each with its page (name, logo, website,
  Facebook, stream address, its own email / phone / WhatsApp, "take it out of Radio Creștin"); the logo editor, the
  stream check and "the same number as the phone" are radio_crestin's form fields (`radio_crestin/widgets/`; the
  station's page answers with their wider policy, `StreamCheckPolicyMixin`); the owner's public
  contacts; up to 5 open "add a station" requests (each a "New station" contact message linked to the owner).
- A music producer: its details (name, logo, where its songs are, rights).
- "Contul meu": the password, the owner's legal details, the terms accepted, and rejecting them.

Every save records an `AgreementAnswer` (with `AgreementAnswerStation` rows), as the website's page did, with the
IP, browser, session and the confirmations of the partner's latest explicit acceptance; the team gets its email.
An answer never changes a station by itself: public details wait for "Review changes" in the admin. A partner sees
and changes only its own agreement's owner and stations (404 otherwise); every change is a POST through a Django
form with CSRF; logos are kept in private storage with the answer.

## Statistici (station owners)

`/parteneri/statistici/` (a nav item, and a summary on the home page) and `/parteneri/statistici/melodii/`: the
owner's own stations only (`?station=<id>` narrows to one; another owner's station is a 404; a producer gets 404),
over the 7 or 30 days that ended yesterday (`?days=7|30`). Views `views/stats.py`, numbers `services/stats.py`.
Aggregates only: nothing about one listener (device, IP, email, browser) is read or shown.

- **Ascultători**: listeners now (the station's count reported in the last hour plus Radio Creștin's stream
  listeners, as the apps add them), on average, the peak (one station), listening hours (listeners × time), songs
  played; the average per day (the day's peak as a dashed line for one station), the average per hour of the day
  (Bucharest time) with the three busiest named, each station side by side, and "Cum numărăm" saying how each is
  counted. Several stations together add their averages (listeners at the same moment).
- **Melodii**: the songs played in the period (cover, title, artist), plays, listeners on average while each played,
  its verified reviews on the owner's stations (all of them: count and average stars) and the latest three inline
  (stars, words, date, the station for an owner of several); searchable by title or artist, sorted by plays,
  rating or reviews, 25 a page. Each links to the reviews page, `partners:reviews`, once the portal has one.
- Charts: the admin theme's bar chart (SVG drawn on the server, hover and arrow keys by the theme's script), its
  screen-reader words in Romanian (`components/bar_chart.py`, `templates/partners/charts/`).
- Where the numbers come from: the **listening days** (`radio_crestin/services/listening_days.py`), filled from the
  now-playing history, which keeps only 7 days. A history row is written when a station's song or listener count
  changes, so its count stands until the station's next row, at most 30 minutes (a longer silence is a gap, not an
  audience). `station_listening_days` keeps per station and Bucharest day the listener-seconds, the seconds with a
  count (their ratio is the time-weighted average), the peak, plays (song starts with a known song), different
  songs, and both per hour of the day; kept for good (a row per station a day). `station_song_days` keeps per song,
  station and day the plays and the audience while it played; kept 35 days. The hourly task
  `update-listening-days` (behind `SETUP_SCHEDULED_TASKS`) fills each day once it is over and the history holds it
  whole (from 00:30 the next day); its first run fills what the history still holds (the backfill).
  `manage.py fill_listening_days` does the same, `--again` recomputes the days already filled.
- Fast: a handful of queries per page whatever the stations, days, songs or reviews (tests assert it); each result is
  cached per owner (`overview_cache.kept`: 5 minutes, a minute for "now"), and left behind when new days are filled
  (`LISTENING`) or a review changes (`REVIEWS`).

## Terms and their versions

- **`TermsVersion`** (`partner_terms_versions`): per kind (station, producer) a version (`2026-12-09`), its title,
  its page on the website (`/termeni-statii/`), what changed (Romanian, for the email and the banner) and its
  confirmations (`[{key, ro, ro_many, en, en_many}]`: the Romanian ticked, the English the App Store evidence
  prints). Written as a draft in the admin ("Terms"), then **published** ("Publish terms", a dialog naming who is
  emailed): `published_at` now, `effective_at` 30 days later. Published words never change.
- **`TermsDecision`** (`partner_terms_decisions`): each partner's accept or reject of a version, explicit or
  tacit, with the email, the confirmations shown, IP, browser, session and time. Append-only and read-only in the
  admin; never deleted with the login (`PROTECT`).
- Publishing emails the partners whose latest decision accepts an earlier version (30 a minute); 7 days before
  `effective_at` they get a reminder; from `effective_at` the daily task (`partners-terms-daily`, 09:00, behind
  `SETUP_SCHEDULED_TASKS`) records a tacit acceptance for whoever didn't decide, and tells them. Until they decide,
  the portal shows a banner on every page (what changed, the date, Acceptă / Respinge).
- The first versions (2026-12-09) came with migration `0002_first_terms`, with an explicit acceptance for every
  agreement whose latest answer accepted.

## Rejecting the terms

On its own page, which names the consequences. In one transaction (`services/rejection.py`): the decision row;
every station of the owner disabled and taken off every platform; a declining `AgreementAnswer`; the agreement
declined; the login deleted and the session ended; a new code, so every link mailed so far stops working. Staff
invite it again with "Invite again" (the request email, with the new link) on the agreement. Then the partner gets a confirmation and the team an email and
an admin notification. The owner, the agreement, its answers and every decision stay, as evidence.

## Staff

The admin's "Partners" (station owners, agreements) and "Terms" (versions, decisions), in English. An owner's and
an agreement's pages show the login (none, created, last sign-in), the onboarding, the terms decided and waiting,
the answers; actions follow the state (review changes, the request email or a reminder, a new secret link, open
its link). An owner or agreement with answers or decisions can't be deleted.

## Settings

- `PARTNER_PORTAL_URL` (env, default `https://admin.radiocrestin.ro`): the portal's address in emails and links.
- The team's emails go to `CONTACT_NOTIFY_EMAILS`, as the website's answers did.
- The agreements' API (`/api/v1/agreements/<code>/`) still answers this release, deprecated: the website no longer
  uses it.
