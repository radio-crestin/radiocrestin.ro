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
- Partners' Server-Timing headers, error tags and "privileged" checks still read `is_staff`: see the audit in the
  release's notes.

## The link: `/parteneri/acces/<code>/`

The request email (`radio_crestin/agreements/request_email_*.txt`) links here: a page of its own outside the admin,
in Romanian (its visitor isn't signed in). `Agreement.code` is the secret.
- No login yet: "Setați parola" (the email shown, read-only; the password twice, Django's validators). Saving
  makes the login, signs the partner in and opens the admin, at the first step.
- A login exists: the admin's sign-in page. The code never signs anyone in after the first time, so a forwarded
  link can't take the account over.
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
  redirect here (`web/src/common/utils/partnerPortal.ts`). Every other `/parteneri/…` address (the old portal's
  pages) goes to `/portal/`.

Signing in, out and the forgotten password are the admin's (allauth: lockouts, rate limits, session limits).
`partners/adapters.py` (`ACCOUNT_ADAPTER`) mails a partner the partners' Romanian password emails
(`templates/partners/emails/`).

## The first steps, in order, can't be skipped

1. The password (the link above).
2. The terms (`/portal/partener/incepe/termeni/`): the current version's confirmations, each ticked
   (`TermsDecision`, explicit).
3. The owner (`/portal/partener/incepe/titular/`): individual, company or organisation, with its legal details; a
   company or an organisation names its legal representative (name, role, email, phone); an individual is its own
   (role "Titular", the login's email). Saved into the owner (`apply_legal_details`) and recorded as an
   `AgreementAnswer` (evidence), with the signer's copy of the email.

The guard sends the partner to the first step not done (`services/onboarding.py`, `views/pages.py`); they resume
where they stopped. `PartnerAccount.onboarded_at` marks them done. Then the home page.

## The partner's pages

- **My stations** (station owners; `admin/partner_stations.py`, proxy `PartnerStation`): its stations that are
  not disabled, each with where it shows; the record page shows what listeners see, "Change details"
  (`views/stations.py`: name, logo, website, Facebook, stream address, its own email / phone / WhatsApp; the logo
  editor, the stream check and "the same number as the phone" are radio_crestin's form fields,
  `radio_crestin/widgets/`, and the page answers with their wider policy, `StreamCheckPolicyMixin`) and "Ask to
  remove" (a dialog; never the only station). "Add a station" (up to 5 open requests, each a "New station" contact
  message linked to the owner) and "Public contacts" (the owner's) are pages of their own (`views/details.py`).
- **My details** (music producers): name, picture, website, email, where its songs are.
- **Terms**: what stands, a new version to accept, the decisions so far, "Reject the terms".
- **My account**: the sign-in (the password through the account pages), the owner and its representative
  ("Change"), the terms, the emails it gets (`views/account.py` `EmailPreferencesForm`), and leaving.

Every save records an `AgreementAnswer` (with `AgreementAnswerStation` rows), as the website's page did, with the
IP, browser, session and the confirmations of the partner's latest explicit acceptance; the team gets its email.
An answer never changes a station by itself: public details wait for "Review changes" in the admin. Logos are kept
in private storage with the answer. Pages are English in the code and Romanian in `partners/locale/ro/` (the old
portal's words); emails are plain Romanian.

## Terms and their versions

- **`TermsVersion`** (`partner_terms_versions`): per kind (station, producer) a version (`2026-12-09`), its title,
  its page on the website (`/termeni-statii/`), what changed (Romanian, for the email and the banner) and its
  confirmations (`[{key, ro, ro_many, en, en_many}]`: the Romanian ticked, the English the App Store evidence
  prints). Written as a draft in the admin ("Terms"), then **published** ("Publish terms", a dialog naming who is
  emailed): `published_at` now, `effective_at` 30 days later. Published words never change.
- **`TermsDecision`** (`partner_terms_decisions`): each partner's accept or reject of a version, explicit or
  tacit, with the email, the confirmations shown, IP, browser, session and time. Append-only and read-only in the
  admin; never deleted with the login (`PROTECT`).
- Publishing emails the partners whose latest decision accepts an earlier version (30 a minute), with a link to
  their Terms page; 7 days before `effective_at` they get a reminder; from `effective_at` the daily task
  (`partners-terms-daily`, 09:00, behind `SETUP_SCHEDULED_TASKS`) records a tacit acceptance for whoever didn't
  decide, and tells them. Until they decide, their pages show a banner (what changed, the date, "Read and accept").
- The first versions (2026-12-09) came with migration `0002_first_terms`, with an explicit acceptance for every
  agreement whose latest answer accepted.

## Rejecting the terms

On its own page, which names the consequences. In one transaction (`services/rejection.py`): the decision row;
every station of the owner disabled and taken off every platform; a declining `AgreementAnswer`; the agreement
declined; the login deleted and the session ended; a new code, so every link mailed so far stops working. Staff
invite it again with "Invite again" (the request email, with the new link) on the agreement. Then the partner gets
a confirmation (a page outside the admin, and an email) and the team an email and an admin notification. The
owner, the agreement, its answers and every decision stay, as evidence.

## Staff

The admin's "Partners" (station owners, agreements) and "Terms" (versions, decisions). An owner's and an
agreement's pages show the login (none, created, last sign-in), the onboarding, the terms decided and waiting, the
answers; actions follow the state (review changes, the request email or a reminder, a new secret link, open its
link). An owner or agreement with answers or decisions can't be deleted. Staff never open the partners' pages.

## Settings

- `PARTNER_PORTAL_URL` (env, default `https://admin.radiocrestin.ro`): the admin's address in emails and links.
- The team's emails go to `CONTACT_NOTIFY_EMAILS`, as the website's answers did.
- The agreements' API (`/api/v1/agreements/<code>/`) still answers this release, deprecated: the website no longer
  uses it.
