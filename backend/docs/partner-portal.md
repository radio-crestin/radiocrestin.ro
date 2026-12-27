# Partners in the admin

How station owners and music producers sign in, accept our terms and keep their details current: they use the
staff admin itself (`https://admin.radiocrestin.ro/portal/`), with their own view of it (app
`superapp/apps/partners/`). Open it before changing a partner page, the terms' versions, or what staff see of a
partner. The owners, agreements and answers it writes: [station-owner-agreements.md](station-owner-agreements.md).

## Who is a partner, and what of the admin is theirs

- **`PartnerAccount`** (`partner_accounts`): one login (`authentication.User`, its email verified) for one
  `Agreement`: a station owner's (all its stations) or a music producer's. The login's email is the owner's
  `email` (a producer's `send_to`); none, or one another account already uses: no login, and the link page says to
  write to us.
- A partner is an account with a `PartnerAccount` that is not a superuser and has no staff role
  (`partners/access.py`: `is_partner`, `owner_for(request)`, `producer_for(request)`). Partners are `is_staff` (the
  admin lets only staff in) and in the **"Parteneri"** group, whose permissions are exactly what the partner admins
  declare (`partner_permissions`), synced after every `migrate` (`access.sync_group`, which also makes older
  partner accounts staff and members).
- **The guard** (`partners/middleware.py` `PartnerGuardMiddleware`): under `/portal/` a partner reaches only
  partner admins (`PartnerModelAdmin`), pages marked `partner_view`, and the admin's own shell listed in
  `PARTNER_ADMIN_URLS` (home, search, shortcuts, notifications, personal settings, appearance, dashboard widgets,
  sign-out). Every other admin page answers 403. Until its first steps are done, every page sends it to its step.
- **`PartnerModelAdmin`** (`partners/partner_admin.py`): the base of every partner admin, always on a proxy model
  (the staff admin stays as it is): the partner's rows only (`partner_queryset`; another partner's row is a 404),
  only the fields it names, none of the staff tools (bulk actions, delete, history, notes, inline edits, metadata,
  import, export, activity); `partner_kind` limits it to station owners or producers. Staff get 403 on it.
- **`partner_view`**: marks a function view or a theme page (`UIPage`, `UIFormPage`) as a partner's (anyone else 403).
- **The sidebar** (`radio_crestin/sidebar.py`): staff's pages never show to a partner; `PARTNER_PAGES` show only
  to partners, by kind. Partners have "Home"; staff "Overview".
- What `is_staff` still means for a partner: the admin lets it in; search, shortcuts, the bell and the settings
  page show it only what its permissions and sidebar allow; Platform health and the API docs need permissions it
  doesn't hold; the Users admin counts it as privileged (only a superuser changes its password, email or second
  factor there); a required second factor (`SUPERAPP_SECOND_FACTOR_REQUIRED`, off) would apply to it too. The
  Server-Timing header goes to superusers only. Error reports tag it `is_partner`. The account menu and the site's
  name call it "Partner" (a station owner) or "Producer", not "Staff" or "Admin" (`SUPERAPP_ROLE_LABEL` → `access.role_label`).

## The login: made at the invite

Each agreement has its partner's login (a User with a `PartnerAccount`) from the start (`services/accounts.py`
`invite`; the user: "create users for the owners which are invited", "so the station owner will be a link to a
user"): made with the agreement, inactive and without a password, its address unverified, in the "Parteneri" group.
Every request email (`agreements.mark_sent`) reuses it and, while the link wasn't used, moves it to the agreement's
current address (so does a change of the owner's or producer's address: `signals/agreements.py`). None for an
agreement without an address, with an address another account signs in with, or whose partner left and wasn't
invited again. Agreements made before 2026-12-12 got theirs from partners migration 0011.

Staff see it as a link to the user's page with where it stands (`services/staff.py` `login_of`): on the owner's
page (a fact at the top, and "Partner login" with the last sign-in and the first steps), on the agreement's, and as
the owners' list's "Partner login" column; the user's page names the owner (or producer) and its agreement, links back
(`staff.user_sections`, through the authentication app's `SUPERAPP_USER_SECTIONS` hook). States: Not invited yet (no request email yet), Invited (the link not
used), Active, Deactivated (by the team), Account deleted (by the partner), No login.

## The link: `/portal/acces/<code>/`

The request email (`radio_crestin/agreements/request_email_*.txt`) links here (`admin:partners_access`,
`views/access.py`); a station owner's, subject "Actualizare stații radio", also has an HTML part
(`request_email_station.html`) whose link shows the primary station's `www.radiocrestin.ro/<slug>/actualizare-date`
and holds `…/actualizare-date/<code>/` behind it, which the website forwards here (without a code, to the admin's
sign-in: `agreement_emails.update_link`). The page is an account page of the admin, in the sign-in card with the site's logo, as `/accounts/login/`
(`templates/partners/access/`; its visitor isn't signed in). `Agreement.code` is the secret.
- Its password not set yet: "Create your account", a sign-up form: the email address (the one we wrote to, which
  the partner may change) and the password twice, Django's validators. Saving sets it (`accounts.activate`),
  activates the login with that address, verified (only the code opens the form, once), moves the owner's address
  (a producer's send_to) to it, signs the partner in and opens the admin, at the first step. An address another
  account has is refused on the form.
- Its password is set: the admin's sign-in page. The code never signs anyone in after the first time, so a forwarded
  link can't take the account over.
- The account deleted: "You deleted your account" (or, for a partner that rejected the terms before 2026-12-11, "You
  rejected the terms"), and no new login, until the team invites it again: a request email sent (or counted as
  sent) after it (`terms.left_since_invited`). Leaving gave the agreement a new code, so only that email's link
  works.
- Staff opening it ("Open its link" on the agreement) see where the login stands, never the form; it doesn't
  count as opened.
- Rate limits per IP: 60 requests an hour, and the agreements' API's limit of 20 wrong codes an hour (shared, so
  guessing here or there counts once). Responses are `no-store` with `Referrer-Policy: same-origin` (not
  `no-referrer`: the browser would post `Origin: null` and the CSRF check would refuse the form).
- "New secret link" (admin) changes the code: the old link stops at once; the login stays.
- The website's links, `/<slug>/actualizare-date/<code>/` and the old `/actualizare-radio/<slug>/<code>/` and
  `/actualizare-producator/<slug>/<code>/`, redirect here (`web/src/common/utils/partnerPortal.ts`). So does `/parteneri/acces/<code>/`, the address of emails
  sent before the move (with the same private headers); every other `/parteneri/…` address (the old portal's pages)
  goes to `/portal/`.

Signing in, out and the forgotten password are the admin's (allauth: lockouts, rate limits, session limits).
`partners/adapters.py` (`ACCOUNT_ADAPTER`) mails a partner the partners' Romanian password emails
(`templates/partners/emails/`).

## The first steps, in order, can't be skipped

Pages in the sign-in card, as `/accounts/login/` (no sidebar, no top bar; `views/onboarding.py`,
`templates/partners/onboarding/`), one section each under a stepper; the fields at the card's large size.

1. The password (the link above): "Vă creați contul cu adresa …", in a sentence (a hidden username field keeps it for
   password managers). Under the password, its rules (Django's validators' own texts, `PartnerPasswordForm.password_rules`)
   tick green as one types (admin.js, `data-password-rules`; RADIO-048); the server still checks them all. "Not a
   common password" is judged in the page with the server's own list (`/portal/parole-uzuale.txt`,
   `views/access.py` `common_passwords`): the password is never sent before the form is.
2. The owner (`/portal/partener/incepe/titular/`, "Cine deține stațiile?", with one sentence on why we ask; RADIO-048):
   an organization (a company, an association, a church: any legal
   entity, with its fiscal code and registration number) or an individual, its name, address, country, a contact
   phone (not published) and its rights. Only the type, the name, the country and the rights are required: an
   organization's CUI, address and phone are optional too (the user, 2026-12-12), and each optional label says
   "(opțional)"; the name
   and address read as the type chosen ("Denumirea organizației" / "Numele și prenumele", `forms.OWNER_WORDING`,
   switched at once by admin.js). The rights are a box per choice (radio_crestin `widgets/rights.py`), under one plain
   sentence ("Bifați licențele cu care difuzați muzica…", approved by the user 2026-12-19): a licence from
   UCMR-ADA, CREDIDAM or UPFR with its number (optional), "Am obținut aprobarea compozitorilor", "Difuzăm doar
   conținut propriu" (alone), or "Altele" with a text; kept
   as text in `rights_info`, a line per choice, which reads back into them (an older free text as "Altele").
   An organization names its representative on the same page (name and position, `OwnerStepForm`); the registration
   number, address, country and phone are folded under "Adresă, nr. de înregistrare, țară, telefon (opțional)", open
   when one has a problem or a value. The page stores what the two pages did: an owner part and a representative part
   in the draft (`with_representative`, a hidden field, says the page names both; a post without it is the owner
   alone, and the representative's page follows).
3. The representative (`…/reprezentant/`), an organization's only: name and position, asked here only when the owner's
   page didn't. No email: the account's address is the one (the user, 2026-12-11). An individual represents itself
   (role "Titular").
4. The terms (`…/termeni/`), accepted by the representative or the person just named ("You accept as …"): each
   confirmation ticked (`TermsDecision`, explicit). Then the owner and the representative become an accepting
   `AgreementAnswer` (evidence, with these confirmations; into the owner at once, `apply_legal_details`), and the
   signer's copy goes to the account's address.

Until the terms, steps 2 and 3 wait in `PartnerAccount.draft`; a step done can be opened again from the stepper. The
guard sends the partner to the step it is on (`services/onboarding.py`, `views/pages.py`); `onboarded_at` marks them
done. A partner whose agreement was already accepted with its owner (the website's old page) has none to do.

Then a station owner goes to My stations, a producer Home. While a station waits (RADIO-046), My stations is a
checklist instead of the list (`views/guide.py` `StationsGuidePage`): "Mai aveți un pas: verificați cele N stații", a
progress bar, each station with its state under its name and a button to the next one (`station_reviews.ORDER`: the
stations' order, then the name); the filters and statistics columns come once every station is checked (a link
with a query, a tab or a station's statistics, still opens the list). Home is "Bun venit" with the same list as
"Primii pași" (again, not for a link with a query). A review confirmed sends the owner to the station's page with
`?checked=changed|same`: "Stația … este verificată", that changes are approved soon, the count, and "Următoarea
stație: …"; after the last one, Home with `?checked=all` ("Toate cele N stații sunt verificate", a button to
Announcements). Every page counts the same way: "1 din 3 stații verificate" (`station_reviews.progress_words`).
On the first visit to Announcements a dialog says announcements show on the station's page on the website and in
the app, and below it shows one a station would post (its WhatsApp group), in a real screenshot of the website's
card (`partners/announcement-card.webp`: an announcement sent from the partner's form and approved, alone on its
station's page, 520 px wide in light mode. A partner sets no icon or category, so it has the website's default "i" tile
and no label; take it again, the same way, when the website's look changes; `views/announcements.py`); it opens by
itself once per partner (`PartnerAccount.announcements_explained_at`) and again from "Unde apar anunțurile?".

Each station waits for its owner's review until the owner
saves its details (one section's dialog, or its review) or confirms them in its review (the user, 2026-12-11: the
stations guide, one station at a time, is gone; its old addresses lead to My stations or the station's review).
Each review is a `StationReview` row (saved or confirmed, who, when, IP, browser), per station and agreement, so a
station given to another owner waits for that owner's.

The review (2026-12-12, `views/station_review.py`): while the station waits, its page starts with "Check this
station" right under the header (`ui_next_step_first`), with how many of the owner's stations are checked when it has
several ("2 din 5 stații verificate", `station_reviews.progress`). "Verifică datele" opens a dialog with every detail
the owner answers for as an input filled in with what stands (the user: "all the fields should be directly
editable"): name, logo, stream address, site, Facebook, public email, phone and WhatsApp (empty: the owner's), the
description, its button's text and link, the RSS feed; the section dialogs' widgets and checks, its problems kept in
the dialog (StationEditPage's form, `station_review.html`, sized by `forms.station_skeleton`). „Confirm datele” does
it in one step: what changed is saved as an answer for staff's review (as a section's dialog saves it) and the review
is recorded as "confirmed"; nothing changed, only the review is, and no answer is made (no email). A section's
dialog, saved, records it as "saved". Then the page loads
again, the sidebar's count with it. A station that waits opens with its review at once from `?review=1` (containers.js `data-ui-open-now`, then the address
drops it): My stations' rows and Home's card link there; a station already reviewed just opens its page.

One definition, `services/station_reviews.py`, drives the station page's review, My stations' "To review" tab and
column (`needs_review_q`, `annotate`), the sidebar's count by "My stations" (`badges.stations_to_review`, cached per owner, forgotten when a
station is reviewed, saved or deleted) and the checklist on My stations and Home (`station_reviews.guide`).
After signing in a partner always lands on Home, unless the link was to one of its own
pages that isn't a list (`middleware.landing`, from the account adapter).

## The partner's pages

- **Home** and **Songs** (station owners): below, "Numbers: the home page and "Songs" in the admin"; a producer's
  home has no numbers.
- **Reviews** (station owners): below, "Reviews and the station's reply".
- **Articles** and **Announcements** (station owners): below, "Articles and announcements: live once approved".
- **My stations** (station owners; `admin/partner_stations.py`, proxy `PartnerStation`): its stations that are
  not disabled, each with where it shows. A row opens the station's page (its review first while it waits). Its
  details: name, logo, website, Facebook, stream address, its own email / phone / WhatsApp, the description, its
  button and the RSS feed (`views/stations.py`, `forms.StationForm`; the logo editor, the stream check and "the same
  number as the phone" are radio_crestin's form fields, `radio_crestin/widgets/`). Their script is in the list's
  and the record page's head (scripts in a container never run; the list loads fully, `ui_boost = False`) and both
  answer with the stream check's wider policy. The record page's right column holds the station's numbers (`views/station_stats.py`,
  `services/station_summary.py`; the user, 2026-12-12: "to the top display the statistics, nicely organized with the
  most important ones", then "integrate the statistics on the right side"): a card loaded after the page (a skeleton
  of its size meanwhile, `<id>/stats/`; on a phone under the header, as every record page's rail), with a 7 / 30 days switch kept in the page's `?days=`, five numbers one a row, each a
  link (listening now; average listeners and listening hours against the days before; uptime and the last outage;
  the rating and the reviews not opened yet), then two compact bar charts of the home's "Busiest hours" kind, the
  average listeners each day and at each hour of the day with its busiest four hours in words ("Most listeners:
  10:00–14:00", `stats.busiest_span`; asked 2026-12-12: per-day bars "like the Home's Ore de vârf", and the hours
  "integrated nicely": in the column, as the main column is longer than it at 1440 and 1920, and on a phone both read
  at full width; no previous period, two bars a day don't fit), then the most played songs, and last "All
  statistics" (a full-width button): the home for this station and these dates, in the same tab (asked 2026-12-12)
  (`?start=&end=&station=`). So the strip under the header keeps only the song playing. Record pages are a step wider than the overview (a 1440 px
  content box, the theme's `--record-max`; Full width in Appearance still wins). A partner's lists (My stations, Songs, Reviews) sit
  in the same centred box as its home, not the whole window as staff's do (asked 2026-12-12; `access.lists_centred`
  puts `el-lists-centred` on <html>). The main column shows what listeners see,
  every field the partner changes in its section ("—" for none; the site there, not under the name), and "Ask to
  remove" in the header's menu (a dialog; never the only station). No "Change details" and no whole form (the user,
  2026-12-12): the pencils of "Public details" and "Listening" open only that section's fields in a dialog
  (`views/stations.py` StationSectionPage, `forms.STATION_SECTIONS`, every StationForm field in one of them; t1's
  `partner_section_url` hook), saved as an answer for staff's review (the station reviewed). The whole form's old
  addresses (`<id>/details/`, `?_edit=1`) open the station's page; a form posted there still saves.
  Each station waits for the owner's review (above, "The first steps"). "Add a station" (up to 5 open requests, each a "New station" contact message linked to the owner) is a
  page of its own (`views/details.py`).
- **My details** (music producers): name, picture, website, email, where its songs are.
- **Terms**: what stands, a new version to accept (who doesn't agree deletes its account before it applies), the
  decisions so far.
- **My account**: the sign-in, the owner and its representative, a station owner's public contacts (for its stations
  without their own), the terms, the emails it gets (a station owner's switch for the email about each new review),
  and leaving. Each "Change", "Change password" and "Delete account" opens in admin_portal's centered dialog (the
  user, 2026-12-11); a save closes it and loads only its section again (`views/pages.py` `SectionDialogMixin`; each
  section of `account.html` is a partial named by its id). Their addresses (`/portal/partener/cont/titular/`,
  `/portal/partener/contacte/`, `/portal/partener/cont/emailuri/`, `/accounts/password/change/`) are pages when
  opened directly. The password dialog is the authentication app's (`PasswordChangeInDialog`), for staff too.
- Forms inside the admin use the admin's own field size (`el-input`, 32 px); the first steps, in the sign-in card,
  the large one (`forms.large_inputs`). The stream address and WhatsApp fields follow the same sizes, the play button
  as tall as its input; fields side by side keep their labels on one line.

Every save records an `AgreementAnswer` (with `AgreementAnswerStation` rows), as the website's page did, with the
IP, browser, session and the confirmations of the partner's latest explicit acceptance; the team gets its email.
An answer never changes a station by itself: public details wait for "Review changes" in the admin. Logos are kept
in private storage with the answer. When staff apply changes (`agreement_changes.apply`), the owner's login gets one
email for that apply, "Modificările pentru <stație> sunt live" (RADIO-047; `services/changes_live.py`, task
`send_changes_live_email`, `emails/changes_live.txt`): what changed, by station, with the station's page on
radiocrestin.ro and the portal. Nothing applied, nothing sent; it is queued after the commit, and a failed email never
undoes the changes (it is logged). A login not past its first steps gets none. Pages are English in the code and Romanian in the admin's catalogue, as the
rest of the admin ([admin-romanian.md](admin-romanian.md)); emails are plain Romanian.

## Numbers: the home page and "Songs" in the admin

A station owner's numbers, aggregates only (never a device, IP, browser or email), for its own stations. Its home in
the admin (`/portal/`: `radio_crestin/views/overview.py` hands a partner to partners `views/home.py`; staff keep the
Overview) is a dashboard of admin_portal widgets on page `partner` (partners `dashboard_widgets.py`; numbers:
`services/stats.py`): listening now, average listeners, listening hours, peak listeners and songs played over the
toolbar's dates, each against the period before; the busiest hours of the day; the most played songs; the uptime of
its streams and their latest outages; each station, for an owner of several, each row a link to that station's page.
It opens on all the owner's stations, every time ("All your stations (3)"); the "Station" chip in the toolbar's row
picks one, with its logo (a list with a search field from 9 stations), and the URL keeps it (`?station=<id>`, so a
link or the back button shows the same; another owner's station is a 404). The page names it as the dashboard's
own parameter (admin_portal `register_dashboard_params`): the toolbar's chips and form keep it, every widget's
fragment gets it, and its cache key counts it. Widgets answer only station owners (403 for staff and producers); a
producer's home has no numbers.

- Now: each station's own count (reported in the last hour) plus those listening through our stream (sessions active
  in the last minute), as the apps add them.
- Days, hours and songs: the daily roll-ups `station_listening_days` and `station_song_days` (radio_crestin
  `services/listening_days.py`, Celery `update_listening_days` at :40 every hour, `manage.py fill_listening_days` to
  backfill), filled from the 7 days of now-playing history once a Romanian day is over, so today shows tomorrow.
  A count stands until the station's next report, 30 minutes at most. A station's average is its time-weighted count
  while it reported one; stations together add their averages; hours add listeners × time; the peak is one station's.
  A filled day counts 0 for a station without listeners (or before it existed), so a quiet station's numbers are
  zeros; only a period with no filled day (today alone) says so in words. In the charts a day or hour is a number
  where the station's server sent a count (0 if nobody listened) and a gap where it sent none; songs played are a
  number on every filled day. Listening now is always a number. Song days are kept 35 days, listening days for good.
- Radio Creștin's own listeners (HLS), apart from the servers' counts: recorded each minute (`hls_listener_minutes`,
  Celery `record_hls_listeners` every minute: one aggregate query over the live sessions, one insert; kept 7 days)
  and rolled up into the same days (`hls_listener_seconds`, `hls_recorded_seconds`, by hour, the HLS peak, and
  `total_peak_listeners`, both at once). Average listeners, listening hours and the busiest hours stack the two,
  „Serverele stațiilor dumneavoastră” and „Radio Creștin (HLS)”, the card's number their total; the peak draws them
  as two lines; each station's row says both. A day or hour before the recording began is a gap for HLS, never 0; a
  station whose server sends no count shows its HLS listeners alone. The design: radio_crestin
  `services/listening_days.py`'s docstring.
- The two streams, checked apart (radio_crestin_scraping `services/stream_checks.py`, Celery `check_station_streams`
  every 5 minutes, and "Scrape now"): the station's page says for each whether it works and since when, „Fluxul
  dumneavoastră” (its server's stream) and „Radio Creștin (HLS)” (stations with a live-streaming pod, asked at the
  pod's `/health`, which is never counted as a listener). The station's overall state, the outages and what the apps
  read stay the uptime reports'.
- Uptime (radio_crestin `services/uptime.py`): the share of time the stations' streams were up, from the stream
  checks' outages (`station_outages`: opened when a station's reports turn down, closed when they turn up, kept a
  year). A station counts from when the log began (its migration; no history before it) or when it was made, until
  now; an outage still open runs until now; the bars are the minutes down per interval. Disabled stations and
  stations without a stream check don't count. The staff Overview has the same card for every station, and
  "Stations down the longest".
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
first; views "Unopened" (first while there are any), "Not replied" (written reviews without a reply: star-only
ratings need none), "Replied", "1–2 stars"; filters `?station=<id>` (its own stations only) and `?song=<id>` (the
songs page links with them). The review column
takes the room (its message on 3 lines, the song after the stars), the others stay narrow
(`partners/static/partners/reviews.css`, the admin's Media; the page loads in full, `ui_boost = False`, so the
stylesheet is always there).

A review's page is one conversation, the same for staff (radio_crestin `admin/review_page.py`, its templates in
`templates/admin/radio_crestin/reviews/`, `static/radio_crestin/admin/review_page.css`):
- the card: who wrote it (an anonymous listener unless an app user's first name), the station and the song as chips
  with their pictures, "acum 2 h" (the date on hover), the stars large with "4 din 5", then the message, the page's
  main text (18 px);
- the station's reply in a band across the card's foot, tinted with the accent (grey when the team hid it, or for
  staff when there is none yet). Without a reply, or while "Edit reply" is open, the owner's band is the reply box
  (`partners/admin/review_reply.html`), a mail composer: the text grows as it is written, its bar says who sees the
  reply and holds "Publică răspunsul ⌘↵"; the count of characters shows past 80% of the limit (`reviews.js`). Saved
  in place with htmx (the page then shows it, `ui:saved`, and a toast), its error under the box, ⌘/Ctrl+Enter sends
  it; without JavaScript a plain form and `?reply=edit`. "Delete reply" asks in a dialog;
- the rail beside it: "Next unopened" (the newest unopened review, with how many are left; the owner's only), "Newer"
  and "Older" (the list's order, newest first; they keep the list the page came from, as its breadcrumb does),
  "Back to reviews"; the station (logo, average stars and number of its public reviews, a link to them). On staff's
  page only (the user's choice: never the owner's), the listener's other reviews (by its app login, else the device
  it wrote from: counted, linked to the list searched for it; none known, no such block), then their own fields:
  Details, the reply's author and email, the reviewer (IP, device, login, email), verified. On a phone and a tablet
  the card comes first.

Partners never see the ID, the dates' fields, the IP, the device, the address or the other technical fields (staff
have them in their own Reviews admin). Another owner's review is a 404; staff get 403 there and keep their own
Reviews admin.

- Unopened: a review with a message whose page the owner hasn't opened yet (`Reviews.owner_opened_at`, set the first
  time the owner opens it; not by staff, the list or the browser's prefetch, which is refused while it is unopened).
  Their number is the badge on the owner's sidebar "Reviews" (`partners/badges.py`, cached per owner for 10 minutes
  and counted again when a review of its stations is saved or opened); the list opens on "Unopened" while there are
  any and marks those rows (an accent dot, bold text). Star-only ratings (song likes too) are never unopened. The
  reviews written before the release are unopened too: they count from day one (the user's choice).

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
    its first steps; off with the switch in "My account" (`PartnerAccount.review_emails`, on by default); at most
    20 a day per owner (Romania's day; a counter in the cache), then nothing more that day: "Reviews" shows them.
- Every email the backend sends counts toward 200 a day (radio_crestin `mail/capped_backend.py`,
  `EMAIL_DAILY_LIMIT`), and notifications (these emails, terms, update emails) stop at 150
  (`EMAIL_DAILY_NOTIFICATION_LIMIT`), so that what anyone can set off never uses up sign-in and password emails
  (allauth's, marked by the account adapter). Past a limit the rest are dropped; the team gets one alert per limit.
- Reviews with an email: 10 an hour per IP (`REVIEW_EMAIL_RATE_PER_IP`); password resets: 10 an hour per IP, 3 per
  address (`ACCOUNT_RATE_LIMITS`). A review's `user_identifier` is never served (null in every answer): it is what
  lets the reviewer's own device change the review's email.

## Articles and announcements: live once approved

A station owner keeps what its stations publish current, and nothing it sends reaches listeners before staff approve
it (the user, 2026-12-12: "display their articles, allow them to edit … their edit will not be overwritten, also
announcements, all these things will be displayed after we approve it, we should receive an email for each
approval"). The rules: partners `services/content_changes.py`; the pages: `admin/partner_content.py` (the owner's),
`admin/content_changes.py` (staff's).

- **Articles** (proxy `PartnerPost` of radio_crestin `Posts`): its stations' articles, from their RSS feeds or
  written here ("Add an article": station, title, text, link, date). The admin's own add and edit dialogs; the edit
  dialog shows the version waiting, if any. A feed article's link is its key in the feed: shown, never changed.
- **Announcements** (proxy `PartnerAnnouncement` of `Announcement`, `owner` set): the owner's own, shown inside its
  stations only (placement "Inside a station") while one of them plays. A short form: title, text (inline markdown),
  a button (its text and link; `action_type` follows the link), which of its stations, start and end. Staff keep the
  rest of an announcement's settings in their own Announcements admin ("From station owners" view).
- **Saving sends a version** (`ContentChange`, `partner_content_changes`): the row listeners see stays as it is
  until approved; a new article is hidden and a new announcement a draft (with a random slug from its first
  station's) until then; something listeners never saw changes at once in its row, still hidden. One version waits
  per article or announcement: a newer one replaces it; saving what listeners already see sends nothing and drops
  the waiting one. At most 20 wait per owner (`MAX_PENDING`). The page then says "Waiting for approval", lists the
  changes as sent and keeps the version listeners see; after a rejection, staff's reason.
- **What only takes away needs no approval**: "Hide" an article and "Show again" one the owner hid that listeners
  saw before; "Stop" an announcement (its end becomes now). An article staff hide in their Posts admin is theirs
  (`Posts.hidden_by`): its owner sees "Hidden by the team" and can't show it again.
- **Staff**: Partners › "De aprobat" (its count in the sidebar, `content_to_approve`): each version field by field,
  before and after (a new one: every field), "Approve" or "Reject" with the reason the owner reads. Approving copies
  the version into the row; a new article shows, a new announcement turns active.
- **The feed never overwrites an approved version**: `Posts.owner_edited_at` (set by the approval) and an owner's
  own article (`source` "owner") are skipped by the feed reader (radio_crestin_scraping `upsert_station_posts`), and
  the nightly cleanup (`delete_old_data`, posts older than 30 days) keeps every article an owner wrote, changed, hid
  or has a version waiting for.
- **Never served while hidden**: GraphQL `posts`, `posts_by_pk`, a station's `posts` and the stations query's latest
  post leave out `hidden` articles; `PostType`'s schema is unchanged (`source`, `hidden`, `hidden_by`,
  `owner_edited_at` excluded). Who owns an announcement is never in the announcements' API.
- **On the station's page**: "Articles and announcements", after Public details: its latest five of each, with their
  status, "+" to add one for this station (`?station=` / `?stations=`) and "N results" to the list filtered to it.
- **Emails** (Romanian, `services/emails.py`, through Celery after the commit; every one counts toward the day's
  limit): to the team (`CONTACT_NOTIFY_EMAILS`), 5 minutes after a version is sent and only if it still waits (quick
  fixes make one email), with its fields and the link to approve it, Reply-To the partner; to the owner's login
  (once past its first steps), when staff approve or reject a version, with the reason and the link to it.

## Terms and their versions

- **`TermsVersion`** (`partner_terms_versions`): per kind (station, producer) a version (`2026-12-09`), its title,
  its page on the website (`/termeni-statii/`), what changed (Romanian, for the email and the banner) and its
  confirmations (`[{key, ro, ro_many, en, en_many}]`: the Romanian ticked, the English the App Store evidence
  prints). Written as a draft in the admin ("Terms"), then **published** ("Publish terms", a dialog naming who is
  emailed): `published_at` now, `effective_at` 30 days later. Published words never change.
- **Publishing quietly** ("Don't notify anyone" in the dialog, `quiet` on the version) is for wording-only changes:
  the terms promise an email 30 days before any important one (section 9). It applies at once, to new partners only.
  Whoever accepted an earlier version stays on that one: no email, reminder, banner or tacit acceptance. A version
  still waiting for decisions keeps waiting under it, and the next one emailed concerns everybody.
- **`TermsDecision`** (`partner_terms_decisions`): each partner's acceptance of a version, explicit or tacit, or its
  account deleted ("Rejected", before 2026-12-11, for a partner that rejected the terms then), with the email, the confirmations shown, IP, browser, session and time. Append-only and read-only in the
  admin; never deleted with the login (`PROTECT`).
- Publishing emails the partners whose latest decision accepts an earlier version (30 a minute), with a link to
  their Terms page; 7 days before `effective_at` they get a reminder; from `effective_at` the daily task
  (`partners-terms-daily`, 09:00, behind `SETUP_SCHEDULED_TASKS`) records a tacit acceptance for whoever didn't
  decide, and tells them. Until they decide, their pages show a banner (what changed, the date, "Read and accept",
  and how to leave: "If you don't agree, delete your account before …").
- The first versions (2026-12-09) came with migration `0002_first_terms`, with an explicit acceptance for every
  agreement whose latest answer accepted.

## Deleting the account

The way out, for a partner that doesn't agree any more or doesn't want to be in Radio Creștin (the user, 2026-12-11:
no "Reject the terms" button anywhere). "Delete account" at the bottom of My account opens a dialog that names the
consequences (each station by name; for a producer, its songs), with a box to tick. In one transaction
(`services/leaving.py`): the decision row (`account_deleted`, its own kind; old `reject` rows stay as they were);
every station of the owner disabled and taken off every platform; a declining `AgreementAnswer`; the agreement
declined; the login deleted and the session ended; a new code, so every link mailed so far stops working. Staff
invite it again with "Invite again" (the request email, with the new link) on the agreement. Then the partner gets
a confirmation (an account page in the sign-in card, and an email) and the team an email and an admin notification. The
owner, the agreement, its answers and every decision stay, as evidence.

## Staff

The admin's "Partners" (station owners, agreements), "De aprobat" (articles and announcements waiting: above) and
"Terms" (versions, decisions). An owner's and an
agreement's pages show the login (none, created, last sign-in), the onboarding, the terms decided and waiting, the
answers; actions follow the state (review changes, the request email or a reminder, a new secret link, open its
link). An owner or agreement with answers or decisions can't be deleted. Staff never open the partners' pages.

## Settings

- `PARTNER_PORTAL_URL` (env, default `https://admin.radiocrestin.ro`): the admin's address in emails and links.
- The team's emails go to `CONTACT_NOTIFY_EMAILS`, as the website's answers did.
- The agreements' API (`/api/v1/agreements/<code>/`) still answers this release, deprecated: the website no longer
  uses it.
