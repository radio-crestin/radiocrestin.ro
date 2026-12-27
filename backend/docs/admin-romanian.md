# The admin in Romanian

How the admin speaks Romanian: the catalogue, its commands, the rules and the glossary. Open it before adding or
changing a text the admin shows, and before translating one.

The whole Django admin (`/portal/`, the sign-in and account pages `/accounts/`, for staff and partners) is in
Romanian, for everyone. Code text stays English inside `gettext` (`_("Add station")`, `{% translate "Save" %}`);
the project catalogue `api/locale/ro/LC_MESSAGES/django.po` holds the Romanian. The public API keeps its language
(below).

## Commands (from `backend/api`)

| Command | What it does |
|---|---|
| `make messages` | Extracts every text the admin can show into the `.po`, keeps the translations made, and prints what is left: the untranslated and the fuzzy entries (`scripts/messages.sh`; needs GNU gettext). |
| `make compilemessages` | Builds `django.mo` and `djangojs.mo` (git-ignored) from the `.po` files: with `msgfmt --check` where GNU gettext is installed, else in plain Python (`python -m superapp.catalogues`); `make start-docker` runs it. `manage.py runserver` and the test runner build a missing or older `.mo` themselves, and runserver restarts when a `.po` changes. The image builds and checks its own (Dockerfile, `messages` stage). |

After code adds or changes texts: `make messages`, translate the entries it prints in `django.po` (an editor or by
hand), remove each `#, fuzzy` flag you checked (a fuzzy entry is the old text's translation, a guess), and look at the
pages: `manage.py runserver` builds the `.mo` again by itself; the Docker stack (`make start-docker`, which mounts
`api/` over the image's files) shows English for a new text until `make compilemessages` and a restart. Tests:
`radio_crestin/tests/test_admin_romanian.py` (the pages, a missing page, a plural, dates, permission names, the
admin's JavaScript and the API's language; the test runner, `superapp/test_runner.py`, builds the `.mo` files once
before the tests start when they are older than the `.po`) and `tests/test_romanian_catalogue.py`, in CI,
in a second, without a database:

- every text a gettext call or a template tag in `superapp/` shows is in the catalogue, translated, not fuzzy (read
  as `make messages` reads it); none is formatted before gettext sees it (`_(f"…")`, `_("…" % x)`); none is
  written in Romanian in the code (the msgid is English; only names and quoted page titles may have diacritics);
- in our apps (radio_crestin, partners, radio_crestin_scraping) every model field has a `_()` label, and no label,
  help text, description or admin message is plain text;
- no empty or fuzzy entry, placeholders kept, three plural forms, no cedilla.

What the catalogue holds: every text of our apps and the shared apps (`superapp/`), of Unfold, import-export,
Celery beat and results, guardian and Turnstile (no Romanian of their own), and of allauth (its own
Romanian lacks diacritics and says "tu": "Conecteaza-te"). Django's own Romanian stays (form errors, validators,
dates); only the texts it leaves in English are added here, also those newer than its Romanian (read from its English
catalogue), and our overrides of its wording where it reads wrong (an entry whose text Django's admin still has, with
a comment saying why, kept by `make messages`: a record's "Events" read "Câmpuri modificate pentru stație în grup
„…”: Ordinea în grup", not its "Ordinea în grup schimbat pentru …"). `djangojs.po` does the same for the admin's
JavaScript that Django ships (the permission picker, the calendar), its overrides too ("%s disponibil" for the plural
lists); our JavaScript takes its words from the page. A text of ours that Django also has ("Save", "Cancel")
is translated here, by the glossary: the project catalogue wins. What other apps never pass through gettext (allauth's
and Celery beat's field names, Django's permission names, stored in English) gets its words from
`radio_crestin/foreign_labels.py`, at startup, without a migration. Error pages (400-500 and a refused form) are the
admin's own (`superapp/urls.py`, `CSRF_FAILURE_VIEW`): Django's are English.

## Where Romanian applies

- `LANGUAGE_CODE = "ro"` and `LANGUAGES` is Romanian only: every page for people (admin, account pages, partners,
  error pages) and everything made outside a request (emails, notifications from background tasks) is Romanian.
  There is no language switch, and a language saved in a person's preferences no longer applies.
- The public API (`/api/`, GraphQL, `/health/`) answers as before: in the language the client asks for (English,
  Romanian or German, by `Accept-Language`), English when it asks for none (`radio_crestin/middleware.py`,
  `PublicApiLanguageMiddleware`). Its answers are codes and data, not sentences, but help texts and Django's own
  messages would otherwise change.
- Dates and numbers: Romanian formats (`superapp/formats/ro/formats.py`): "15 oct 2026, 11:21", "15.10.2026",
  "1.234,5"; relative times "acum 5 min.", "ieri".
- Tests run in English (the test runner `superapp/test_runner.py`, also in `--parallel` workers and after each
  request): every test asserts the English source text. A test that checks Romanian uses `site_language()` from
  there.
- Text a model, form or template writes without `gettext` stays English: a model field without a label gets an
  English one from its name ("First name"), so give every field a `_("…")` label.

## Rules for the Romanian

- **Plain, natural Romanian** with all diacritics, and ș ț with the comma below (U+0219, U+021B), never ş ţ with
  the cedilla. Quotes „…”, the ellipsis …, `e-mail` with a hyphen.
- **The person is addressed formally** ("dumneavoastră"): "Nu aveți acces la această pagină.", "Alegeți un fișier
  mai mic.", "Ștergeți 3 stații?". Never "tu".
- **Buttons and menu items**: short, verb + noun, the verb in the short imperative: "Adaugă stație", "Salvează",
  "Șterge", "Exportă melodiile", "Trimite e-mailul". No full stop. Everything else that asks the person to do
  something (sentences, help texts, a field's placeholder) uses the formal imperative: "Căutați după nume sau
  slug", "Alegeți…", "Adăugați o notă…".
- **One English word, two meanings**: give the code a context (`pgettext_lazy("changes to check", "Review")`), so
  each gets its own translation: "Review" alone is a listener's review ("Recenzie"), with that context "Verificare".
- **Sentence case**, as the English: only the first word and proper names start with a capital. A lowercase English
  text (a model's name, a word that goes inside a sentence) stays lowercase: "station" → "stație", "now playing" →
  "în difuzare acum". The theme capitalises titles itself.
- **Toasts**: past participle, short: "Modificări salvate", "Stație adăugată", "Link copiat".
- **Empty states**: "Încă nu există stații." / "Stațiile apar aici după ce le adăugați."
- **Errors**: what happened and what to do, no blame: "Fișierul e prea mare. Alegeți unul de cel mult 5 MB."
- **Plurals** (`ngettext`) have three forms: `msgstr[0]` one ("1 stație"), `msgstr[1]` few: 0, 2–19 and those
  ending in 01–19 ("3 stații"), `msgstr[2]` many: 20 and more ("20 de stații", with "de").
- **Placeholders** stay exactly as they are: `%(name)s`, `%s`, `%d`, `{0}`, `{name}`, HTML tags and entities.
  Their order may change. When a placeholder is a model's name or a word whose gender is unknown, word the
  sentence so it needs no agreement: "Încă nu există %(name)s." rather than "Niciun %(name)s".
- **Keep in English**: Radio Creștin, product names (Unfold, Celery, PostHog, Google, WhatsApp, Facebook, YouTube,
  App Store), HLS, URL, API, ID, CSV, JSON, HTML, Markdown, cron, technical values and codes, and format names
  such as `DATETIME_FORMAT` (left as they are).
- A text that is already Romanian in the code (some partner widgets) is copied unchanged.

## Glossary: one name per thing

### Radio Creștin

| English | Romanian |
|---|---|
| station, stations | stație, stații |
| station group | grup de stații |
| stream (a station's audio address; "live stream") | flux, fluxuri ("flux live", "adresa fluxului", as the partner pages say) |
| now playing | în difuzare acum |
| now playing history | istoricul difuzărilor |
| play, plays (a song played on a station) | difuzare, difuzări |
| song, songs | melodie, melodii |
| artist | artist |
| album | album |
| lyrics | versuri |
| cover, artwork (a song's picture) | copertă |
| logo (a station's) | siglă |
| thumbnail | miniatură |
| picture, image | imagine |
| background image | imagine de fundal |
| listener, listeners | ascultător, ascultători |
| listening session | sesiune de ascultare |
| listening hours | ore de ascultare |
| Listening (a station's section: its stream, transcoding, gain, uptime check) | Stream audio |
| peak (listeners) | vârf (short label), număr maxim de ascultători |
| busiest hours | ore de vârf |
| uptime | disponibilitate |
| up / down (a station, a stream) | funcționează / nu funcționează; short, in a list or a badge: oprită (a station: "Încă oprită", "Oprită la 14:05"), for durations use „durata întreruperilor” or „minute de întrerupere” |
| outage | întrerupere |
| metadata | metadate |
| metadata scraper, scraper | colector de metadate, colector |
| metadata category, scraper category | categorie de metadate |
| playlist, playlist item | playlist, element din playlist |
| platform (where a station shows) | platformă |
| review, reviews | recenzie, recenzii |
| reply (to a review) | răspuns |
| rating, stars | notă, stele |
| station owner | proprietar de stație (proprietar) |
| partner, partners | partener, parteneri |
| partner account | cont de partener |
| producer (music) | producător |
| titular (the legal holder named at onboarding) | titular |
| representative | reprezentant |
| job title (representative) | funcție |
| position (display order) | poziție |
| legal details | date juridice |
| public contacts | date de contact publice |
| agreement | acord |
| agreement answer (staff) | răspuns la acord |
| changes in review (partners) | verificăm modificările |
| terms, terms version | termeni, versiune a termenilor |
| terms decision | decizie privind termenii |
| accept / reject (terms) | acceptă / respinge |
| tacit acceptance | acceptare tacită |
| evidence | dovadă, dovezi |
| update email | e-mail de actualizare |
| contact message | mesaj de contact |
| new station request | cerere de stație nouă |
| announcement | anunț |
| announcement category | categorie de anunțuri |
| story, stories | poveste, povești; not „de poveste” (it reads as "fairy-tale"): „aprecieri la povești” |
| slide | slide, slide-uri |
| call to action (CTA) | îndemn la acțiune; in short labels îndemn |
| CTA taps, CTA rate (taps and swipes) | accesări ale îndemnului, rata de accesare a îndemnului |
| profile (who signs stories and comments) | profil |
| push notification | notificare push |
| form, question, answer | formular, întrebare, răspuns |
| results | rezultate |
| post (an article on the website) | articol |
| daily verse | versetul zilei |
| app user | utilizator al aplicației |
| device, device ID | dispozitiv, ID de dispozitiv |
| share link, visit, click | link de distribuire, vizită, clic |
| session recording | înregistrare de sesiune |
| thumbnail check | verificare de miniatură |
| website, app | site, aplicație |
| Overview (the admin's home) | Prezentare generală |

### The admin

| English | Romanian |
|---|---|
| API reference | documentație API |
| admin | administrare |
| staff, staff member | echipă, membru al echipei |
| user, group, role, permission | utilizator, grup, rol, permisiune |
| superuser | superutilizator |
| record (one row of a model) | înregistrare |
| list, view (a list's saved tab) | listă, vizualizare |
| filter, search | filtru, căutare |
| column, row, field, section | coloană, rând, câmp, secțiune |
| drawer, dialog, tab | panou, dialog, filă |
| module, widget, chart | modul, widget, grafic |
| dashboard | tablou de bord |
| command palette, shortcut | paleta de comenzi, scurtătură |
| notification, note, timeline | notificare, notă, cronologie |
| history, activity, audit trail | istoric, activitate, jurnal de audit |
| settings, appearance, theme | setări, aspect, temă |
| light / dark / system (theme) | luminoasă / întunecată / ca sistemul |
| backup | copie de rezervă |
| restore | restaurează |
| background task, periodic task | sarcină în fundal, sarcină periodică |
| queue, worker | coadă, worker |
| health check | verificare de funcționare |
| sign in (button) / sign-in (noun) | Intră în cont / autentificare |
| sign out | Ieși din cont |
| account, profile, session | cont, profil, sesiune |
| password, email | parolă, e-mail |
| second factor, two-factor authentication | al doilea factor, autentificare în doi pași |
| passkey, authenticator app | cheie de acces, aplicație de autentificare |
| recovery codes | coduri de recuperare |
| invitation | invitație |
| directory sign-in (Google Workspace and the like) | autentificare prin director |
| link, file, upload | link, fișier, încărcare |

### Buttons

| English | Romanian |
|---|---|
| Add, Save, Delete, Edit / Change | Adaugă, Salvează, Șterge, Modifică |
| Cancel, Close, Done, Back, Next | Renunță, Închide, Gata, Înapoi, Înainte |
| Continue, Send, Confirm, Apply | Continuă, Trimite, Confirmă, Aplică |
| Search, Filter, Reset, Clear | Caută, Filtrează, Resetează, Golește |
| Export, Import, Download, Upload | Exportă, Importă, Descarcă, Încarcă |
| Copy, Open, View, Show, Hide | Copiază, Deschide, Vezi, Afișează, Ascunde |
| Archive, Publish, Approve, Reject | Arhivează, Publică, Aprobă, Respinge |
| Review changes | Verifică modificările |
| Try again, Refresh | Încearcă din nou, Reîncarcă |
| Remove | Elimină |
