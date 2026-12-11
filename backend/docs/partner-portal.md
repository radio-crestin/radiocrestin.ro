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

- A station owner: a card per station (logo, name, where it shows), each with its page (name, logo, website,
  Facebook, stream address, its own email / phone / WhatsApp, "take it out of Radio Creștin"); the logo editor, the
  stream check and "the same number as the phone" are radio_crestin's form fields (`radio_crestin/widgets/`; the
  station's page answers with their wider policy, `StreamCheckPolicyMixin`); the owner's public
  contacts; up to 5 open "add a station" requests (each a "New station" contact message linked to the owner).
- A music producer: its details (name, logo, where its songs are, rights).
- "Contul meu": the password, the owner's legal details, the terms accepted, and rejecting them; a station owner's
  switch for the email about each new review.

Every save records an `AgreementAnswer` (with `AgreementAnswerStation` rows), as the website's page did, with the
IP, browser, session and the confirmations of the partner's latest explicit acceptance; the team gets its email.
An answer never changes a station by itself: public details wait for "Review changes" in the admin. A partner sees
and changes only its own agreement's owner and stations (404 otherwise); every change is a POST through a Django
form with CSRF; logos are kept in private storage with the answer.

## Numbers: the home page and "Songs" in the admin

A station owner's numbers, aggregates only (never a device, IP, browser or email), for its own stations. Its home in
the admin (`/portal/`: `radio_crestin/views/overview.py` hands a partner to partners `views/home.py`; staff keep the
Overview) is a dashboard of admin_portal widgets on page `partner` (partners `dashboard_widgets.py`; numbers:
`services/stats.py`): listening now, average listeners, listening hours, peak listeners and songs played over the
toolbar's dates, each against the period before; the busiest hours of the day; the most played songs; each station,
for an owner of several. Its "Station" chip picks one station or all (`?station=<id>|all`, kept in the session; another
owner's station is a 404). Widgets answer only station owners (403 for staff and producers); a producer's home has no
numbers.

- Now: each station's own count (reported in the last hour) plus those listening through our stream (sessions active
  in the last minute), as the apps add them.
- Days, hours and songs: the daily roll-ups `station_listening_days` and `station_song_days` (radio_crestin
  `services/listening_days.py`, Celery `update_listening_days` at :40 every hour, `manage.py fill_listening_days` to
  backfill), filled from the 7 days of now-playing history once a Romanian day is over, so today shows tomorrow.
  A count stands until the station's next report, 30 minutes at most. A station's average is its time-weighted count
  while it reported one; stations together add their averages; hours add listeners × time; the peak is one station's.
  Song days are kept 35 days, listening days for good.
- A day without numbers (today, or before the station reported) is a gap, not a zero, and the period before counts
  only the days whose counterpart has numbers. Days are cached 5 minutes per set of stations and dates, and dropped
  as soon as new days are filled (`overview_cache.LISTENING`).

"Songs" (partners `admin/partner_songs.py`, a `PartnerModelAdmin` on the proxy `PartnerSong`, view only): the songs
its stations played in the last 30 or 7 days (the tabs; days that are over), with plays, average listeners while it
played, and its verified reviews on the owner's stations (how many, average stars); sortable by each, searchable by
song or artist, filtered by station and "With reviews". A song's page: its plays and listeners per station, and its
latest reviews, each leading to the review in "Reviews" (where the owner replies). Another owner's song is a 404,
staff get 403.

## Reviews and the station's reply

A station owner's "Reviews" in the admin (partners `admin/partner_reviews.py`, a `PartnerModelAdmin` on the proxy
`PartnerReview`; `services/reviews.py`): the public (verified) reviews of its stations that aren't disabled, newest
first; views "Not replied" (written reviews without a reply: star-only ratings need none), "Replied", "1–2 stars";
filters `?station=<id>` (its own stations only) and `?song=<id>` (the songs page links with them). A review's page
shows the reply; "Reply" / "Edit reply" open a dialog (at most 2000 characters), "Delete reply" asks first.
Another owner's review is a 404; staff get 403 there and keep their own Reviews admin. The reviewer's address, IP
and device never show (the proxy's name leaves the IP out).

- The reply (`Reviews.station_reply`, `_at`, `_by`; radio_crestin `services/review_replies.py`) is public at once:
  /api/v1/reviews (pages: `limit`, `offset`), the stations' reviews and GraphQL serve `station_reply` and
  `station_reply_at` (null when hidden); the public GET answers per 10-second window, so it shows within seconds.
  Saving it leaves the review's own `updated_at` alone.
- Staff see it on the review's admin page (who wrote it, when, whether the reviewer was emailed) and can "Hide
  reply" (`station_reply_hidden_at`: the API stops serving it; the owner sees it marked hidden and can no longer
  change or delete it) or "Show reply" again (no email).
- The reviewer's email (`Reviews.email`, optional when writing a review) is private: never served, never shown to
  the owner, left out of exports, on the admin page only for people who may change reviews; kept only for the
  reply email and deleted with the review. Anyone can type any address, so: an update sets it only when the review
  has none or comes from the device that wrote it (`user_identifier`), and every reply email carries a "not me /
  stop" link (radio_crestin `services/reviewer_email.py`: a signed token naming the review and a fingerprint of the
  address; `/api/v1/reviews/email/<token>/` asks, then takes the address off). No confirmation email first (it
  would cost one more email per review against the 200 a day).
- Emails (Romanian, `services/emails.py`, through Celery after the commit, Reply-To contact@radiocrestin.ro):
  - to the reviewer who left an address, 10 minutes after the reply is published or edited (a quick fix goes in
    the same email): the station's name, the stars, the date, the reply, the station's reviews on radiocrestin.ro
    and the stop link, never the review's own text; at most one reply email a day per address
    (`station_reply_emailed_at`); a deleted or hidden reply sends nothing.
  - to the owner's login, for each new review with a message (radio_crestin's `review_written`: a new review with
    one, or a star-only one that gets one), with the link to its page in the admin; only once the login finished
    its first steps; off with the switch in "Contul meu" (`PartnerAccount.review_emails`, on by default); at most
    20 a day per owner (Romania's day; a counter in the cache), then nothing more that day: "Reviews" shows them.
- Every email the backend sends counts toward 200 a day (radio_crestin `mail/capped_backend.py`,
  `EMAIL_DAILY_LIMIT`); past it the rest of the day's are dropped and the team gets one alert.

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
