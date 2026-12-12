# Django SuperApp - Authentication
[CHANGELOG.md](CHANGELOG.md) lists the changes of every version and the upgrade steps to do by hand after `copier update`.

### What you get

![Sign-in page](docs/screenshots/sign-in.png)
**Sign-in page** in the admin's colours: email and password, or a sign-in code by mail.

![Second factor](docs/screenshots/second-factor.png)
**Second factor**: an account with an authenticator app or a passkey confirms every sign-in.

![Second factor required](docs/screenshots/second-factor-required.png)
**Required for staff**: staff without a second factor wait on the setup page until they add one.

![Account locked](docs/screenshots/account-locked.png)
**Account lockout**: five failed sign-ins in a row lock the account for 15 minutes, longer after each further lock.

![User actions](docs/screenshots/user-actions.png)
**User admin**: unlock an account, reset a second factor or send an invite from the user list.

### Getting Started
1. Create the project with `django_superapp bootstrap-project` (run `django_superapp docs` to download the latest best practices).
2. Setup `authentication` app using the below instructions:
```bash
cd my_superapp;
cd superapp/apps;
django_superapp bootstrap-app \
    --template-repo https://github.com/django-superapp/django-superapp-authentication ./authentication;
cd ../../;
```
3. `make migrate`: the app ships its migrations (`superapp.yml`: `migrations: shipped`); don't generate any for it in
the project.

### Requirements
Python 3.13, Django 6.0 and django-unfold 0.111 (admin-portal's unfold 0.111 version), with the official
`django-allauth` release and exact pins for every dependency in `requirements.txt`.

### Sign-up and admin access
Self sign-up is **closed by default** and new users are **not staff by default**:

| Setting | Default | Effect |
|---|---|---|
| `SUPERAPP_ACCOUNT_SIGNUP_OPEN` | `False` | `True` opens `/accounts/signup/` (and lets Google/SMS logins create accounts). While closed, the sign-up page shows "Sign Up Closed" and the login page hides its sign-up link. |

Users created through sign-up (account form, social or SMS login) never get `is_staff` or `is_superuser`, even with
sign-up open: an admin grants access explicitly. `createsuperuser` is unchanged.

Both rules live in `superapp.apps.authentication.adapters.SuperAppAccountAdapter`, the default `ACCOUNT_ADAPTER`.
A project with its own adapter should subclass it to keep them.

### Users
- `User.is_unverified` is `True` while neither the email address nor the phone number is verified.
  `User.is_anonymous` is always `False` for stored users (Django's meaning), so unverified staff users get their
  permissions.
- The sign-in pages (`allauth/layouts/base.html`) use the admin's unfold theme through the `unfold_site_context`
  template tag (`UNFOLD["COLORS"]`, `STYLES`, `SITE_FAVICONS` and `THEME`) and admin_portal's theme assets: its
  stylesheet and Alpine's CSP build with the theme's components. Like every admin page they run under the strict
  Content Security Policy (no `'unsafe-eval'`, no inline scripts): the passkey steps start from allauth's
  `data-allauth-onload` data blocks, never an inline script.

### Configuring login
Set these in the project's `superapp/settings.py` instead of editing this app's `settings.py` (edits there conflict on
every copier update):

- `SUPERAPP_LOGIN_URL` (default `"account_login"`, allauth's login page at `/accounts/login/`: email and password,
  "Mail me a sign-in code" when `ACCOUNT_LOGIN_BY_CODE_ENABLED`, and the configured social providers).
  `/accounts/` (URL name `homepage_login`) redirects there.
- Any of the allauth, user-session and phone-number options set in `settings.py` (`ACCOUNT_*`, `SOCIALACCOUNT_*`,
  `ACCOUNT_ADAPTER`, `ACCOUNT_FORMS`, `ALLAUTH_UI_THEME`, `USERSESSIONS_TRACK_ACTIVITY`, `PHONENUMBER_*`) is applied
  with `setdefault`: a value defined by the project wins.
- `ACCOUNT_REAUTHENTICATION_REQUIRED` (default `True`): adding, removing or making primary an email address, and
  connecting or disconnecting a social account, ask for the password (or the second factor) again unless the session
  confirmed it in the last 5 minutes (`ACCOUNT_REAUTHENTICATION_TIMEOUT`).

Example, email and password only:
```python
ACCOUNT_LOGIN_BY_CODE_ENABLED = False
SOCIALACCOUNT_ENABLED = False
```

### Sessions
`allauth.usersessions` (the "Sessions" page and the session admin) stores the session key in a 40-character column.
With signed cookie sessions (`SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"`, the
default-project's choice) the key is the whole cookie, so tracking would fail on every login, and such sessions can't
be listed or ended server-side anyway. The app and its middleware are therefore installed only when the project uses
another session engine.
Without the app, `/accounts/sessions/` (still named `usersessions_list`) is a page that says the server keeps no
session list and points to what does end sessions: signing out, changing the password (which signs out every other
browser), and the session limits below.

### Mail

Sign-in codes, second-factor and password-reset mail, invites and lockout alerts go out only through a configured
provider:

| Configured | Mail goes |
|---|---|
| `RESEND_API_KEY` (and `RESEND_FROM_EMAIL`) in the environment | through Resend's SMTP relay |
| the project's own `EMAIL_BACKEND` or `EMAIL_HOST` | as the project set it |
| admin-portal's Settings > Mail, while on | through the relay set there |
| nothing | **printed to the log** (Django's console backend): nothing is sent |

Without `RESEND_API_KEY` every email is printed to the log, nothing is sent: tests, harness projects and dev never mail
real people, and a missing relay shows up as mail in the log instead of SMTP errors. With admin-portal installed its
Settings > Mail backend stays and only its fallback (`SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND`, unless the project set
it) becomes the console. Tests use Django's in-memory backend (`mail.outbox`) whatever is configured. An empty
`RESEND_API_KEY=` counts as not set.

### Upgrading
- Personal details as Stripe's page needs admin-portal 0.16 (`extend_profile_section`); with an older one this app
  adds nothing there. The Sign-in section is gone: Password and Email are rows of the portal's User section, changed
  from its "Edit" dialog; the passkeys are rows of Two-step authentication; each connected account is a section of its
  own. A link of the project's to `#section-sign-in` goes to `#section-user` instead.
- `ACCOUNT_REAUTHENTICATION_REQUIRED` is now `True` by default: changing the account's email addresses or connected
  accounts asks for the password again (Configuring login). A project that wants allauth's old default sets it to
  `False`.
- With admin-portal's Settings › Personal details, staff manage their own sign-in, passkeys, two-step authentication
  and sessions there; `/accounts/2fa/`, the passkey list, `/accounts/sessions/` and `/accounts/3rdparty/` send them
  there (Personal details, below).
- Directory sign-in is off unless the project turns it on: a project that signs in with a directory sets
  `SUPERAPP_DIRECTORY_SIGN_IN = True` in its settings (or the environment variable) before it updates. Its connection
  and accounts stay as they are; while it is off, directory accounts can't sign in and any that are signed in are
  signed out at their next request.
- Passkey answers are read by their shape and failed tries counted by address: `MFA_FORMS` gains this app's forms for
  the passkey pages (a project's own entry for the same page wins; see Passkey answers). No migration.
- Migration `0011_directory_sign_in` adds `User.source` ("local" for every existing account),
  `User.directory_object_id` and the directory connection tables. Run `make lock` and rebuild: directory sign-in adds
  ldap3 and pyasn1 (pure Python). Nothing changes until a directory connection is enabled in the admin.
- Migration `0010_user_role_rolegroup` adds `User.role` (empty for every account) and the `RoleGroup` table. Nothing
  changes until the project sets `SUPERAPP_ROLES` or `SUPERAPP_SCOPE_MODEL`. Projects with their own migrations in this
  app after `0009` run `python manage.py makemigrations authentication --merge`.
- Migrations `0008_signinlockout` and `0009_invite` add the lockout and invite tables; `allauth.mfa` brings its own.
  Run `make lock` and rebuild: the `mfa` extra of django-allauth adds fido2 and qrcode.
- Migration `0007_alter_user_is_staff_default` changes only the default of `User.is_staff` (no data change). Projects
  that added their own migrations to this app after `0006` get two leaf migrations: run
  `python manage.py makemigrations authentication --merge`.
- The allauth page layout loads the django-unfold 0.111 Alpine plugins (`unfold/js/alpine/...`) and admin_portal's
  theme assets (`admin_portal/theme/...`); it needs unfold 0.111 and an admin_portal with the theme (v0.7.0 or later).
- Removed or changed defaults and every manual step are listed in [CHANGELOG.md](CHANGELOG.md).

### Second factor
`allauth.mfa` is installed with the authenticator app (TOTP), passkeys (WebAuthn) and recovery codes
(`/accounts/2fa/`).

- **Required for staff.** Staff and superusers must have an authenticator app or a passkey (recovery codes are only
  a backup). Nobody is blocked from signing in: after an allauth sign-in without one, the session is held on the
  setup page until one is added (every other page redirects there; other methods get 403). The first factor can be
  added right after signing in without typing the password again. Sessions not made by allauth (existing ones,
  `force_login` in tests, a project's own `login()`) are not held. `SUPERAPP_MFA_SETUP_EXEMPT_PATHS` lists path prefixes that open while held.
  `SUPERAPP_SECOND_FACTOR_REQUIRED = False` (default `True`) makes it optional for everyone: nobody is held, and
  anyone may remove their last factor. An account that has one is still asked for it at every sign-in.
- **Continue after the setup.** The recovery codes page (where allauth ends the first authenticator app or passkey)
  and the setup page, once a factor exists, offer **Continue** (`/accounts/2fa/continue/`): it goes to where the
  held sign-in was headed (the sign-in's `next`, else the first page the hold redirected) when that is a page of this
  site, else to `LOGIN_REDIRECT_URL` (the admin index with admin-portal).
- **Every second-factor page in the sign-in layout**, the passkey pages included (add, list, rename, remove,
  confirm, sign-up): this app overrides each `mfa/` template of allauth that renders a page. Passkey buttons are
  started by allauth's `onload.js` from JSON data blocks, so they work under the strict Content Security Policy.
- **The last factor stays.** An account that must have one can't remove its last authenticator app or passkey
  (`SuperAppMFAAdapter`, the default `MFA_ADAPTER`); recovery codes can only be regenerated.
- **A TOTP code works once**, also when the cache loses allauth's marker: each authenticator app stores the step of
  the last code it accepted (`Authenticator.data["last_step"]`) and refuses that step and earlier ones. The code
  typed to set up the app counts as used (`totp_once.py`).
- **Secrets at rest.** TOTP secrets and recovery-code seeds are stored as allauth stores them, in
  `mfa_authenticator.data`, without encryption. allauth's `encrypt`/`decrypt` hooks get the text only, not the
  account, so a key could not be bound to the user; protect database access and backups. The Authenticator admin
  never shows `data`.
- Passkeys need HTTPS (browsers allow `localhost`). Passkey-only sign-in is off (`MFA_PASSKEY_LOGIN_ENABLED`).
  While sign-up is closed, `MFA_ALLOW_UNVERIFIED_EMAIL` defaults to `True` so staff with an unverified address can
  finish the setup. Every `MFA_*` setting of the project wins (`setdefault`).

### Personal details
With admin-portal's **Settings › Personal details** (admin-portal 0.16 or later: `settings_groups/profile.py` with
`extend_profile_section`), everything about the account's own sign-in is there, laid out as Stripe's page: this app's
rows in the portal's User section and its own sections (`profile_sections.py`). Every change goes through the flow that
already guards it:

| Section | Shows | Changes through |
|---|---|---|
| User (the portal's) | Name; this app's Password (an (i): changing it signs you out everywhere else) and Email (unverified marked) in the places of the portal's read-only rows; a directory account's are the directory's | "Edit": the name in the dialog, and under it "Change password" (or "Set password") and "Change email": allauth's pages, which ask for the password again |
| Google account (one per provider) | with `allauth.socialaccount` on: a section per connected account, titled by its provider, with its picture (or initials), name and email; one per configured provider not connected yet | "Disconnect Google account" (filled red; allauth's connections, which keep a way to sign in), "Connect Google account" (the provider's sign-in) |
| Passkeys | what they are, a line of help | "+ Add passkey" (allauth's add, which asks who you are first) |
| Two-step authentication | a row per method: the authenticator app and each passkey or security key (Method, Device, Date added, which sorts), the default one marked, the recovery codes left | per row Rename (allauth's), Remove (this app's; the last second factor stays), Make default; Add authentication method; view and generate codes |
| Sessions | each signed-in browser (`allauth.usersessions`), or the session limits (signed cookie sessions) | allauth's sign out of the other sessions, and ending one session (allauth's `end_sessions`) |

- A connected account's picture is the provider's https one (`SocialAccount.get_avatar_url()`): Personal details'
  Content Security Policy lets the browser load images from that origin on that page only, without a referrer; the
  initials show when there is none or it can't load.
- Confirmations (remove, disconnect, sign out) open in the portal's dialog. Their form posts as a page to the view that
  does the change, so a reauthentication on the way (allauth's) comes back and finishes the action.
- The default method is the one the sign-in's second step offers first (the authenticator app unless the account
  chose its passkeys); every method still works. It is a mark in `mfa_authenticator.data`, next to `last_step`.
- The account pages Personal details shows (`/accounts/2fa/`, `/accounts/2fa/webauthn/`, `/accounts/sessions/`,
  `/accounts/3rdparty/`; the passkey list to Two-step authentication, where the passkeys are) send there whoever may
  open the admin, except a sign-in held on the second-factor setup;
  everyone else keeps them, under the same URL names. The other account pages lead back ("← Personal details"), and a
  changed password and Continue after the recovery codes come back to it.
- With an admin-portal without Personal details (or before 0.16) nothing of this is added and the account pages stay
  as they were.

### Account lockout
Five failed sign-ins in a row (wrong password or wrong second-factor code) lock the account for 15 minutes; each
further lock in a row doubles the time, up to a day. A lock refuses password sign-ins (before the password is
checked) and the second-factor step; live sessions go on. A complete sign-in clears the count. Emails without an
account are counted and locked the same way (keyed by a hash), so the answer never tells whether an account exists.
The state is in the database (`SignInLockout`), never only in the cache.

| Setting | Default | Effect |
|---|---|---|
| `SUPERAPP_LOCKOUT_FAILURES` | `5` | Failures in a row before a lock; `0` turns the lockout off. |
| `SUPERAPP_LOCKOUT_MINUTES` | `15` | First lock, and the window in which failures count as "in a row". |
| `SUPERAPP_LOCKOUT_MAX_MINUTES` | `1440` | Longest lock; a day without a failure ends the streak. |
| `SUPERAPP_LOCKOUT_ALERT_AFTER` | `3` | From this lock in a row, an alert is logged at ERROR and mailed to `ADMINS` (none set: no mail). |

Every lock is logged at WARNING on `superapp.authentication.security` and sent as `lockout.account_locked`; the
alert as `lockout.repeated_lock_alert` (connect a receiver to page someone). Admins unlock with Users › "Unlock
sign-in" or `python manage.py unlock_account <email>`. allauth's own rate limits stay on top (per address, IPv6
grouped by /64 with `ALLAUTH_RATE_LIMIT_IPV6_PREFIX`, and per email). A project that sets `MFA_FORMS` itself should
point `"authenticate"` to `superapp.apps.authentication.forms.LockAwareAuthenticateForm`.

### Session limits
| Setting | Default | Effect |
|---|---|---|
| `SUPERAPP_SESSION_IDLE_SECONDS` | `3600` | A signed-in session without a request for this long is signed out. |
| `SUPERAPP_SESSION_ABSOLUTE_SECONDS` | `43200` | A session is signed out this long after its sign-in, however active. |

`None` or `0` turns a limit off. Both timestamps live in the session, so every session engine works; sessions from
before count from their next request. Token-authenticated API requests (a token a backend knows) are not touched; a
request whose `Authorization: Token` header no backend knows runs as nobody, never as the browser session's account,
so the second-factor hold, these limits and the directory's checks still apply to that session.

### Admins and other admins' accounts
For another staff or superuser account, only a superuser sets the password, resets the second factor (Users ›
"Reset second factor"), removes a single factor, sends an invite or changes the email address, in the user admin and
in the email address admin alike, and adds, changes or removes its connected social accounts: with only the model
permissions, an editor gets a form error or 403 there, its bulk delete and "Mark as verified" too, and only
superusers import those two models. The connected accounts' OAuth tokens are superusers' only (none added by hand),
and their values never show, not even to them. Nobody sets the password or resets the second factor of an account
with a pending invite. `is_superuser` is read only for non-superusers. Your own second factor is changed on Settings ›
Personal details (below), not in the user admin.

**Step-up:** setting a password, resetting or removing a second factor, sending an invite and unlocking ask for the
second factor again when the last confirmation (or the sign-in) is older than `SUPERAPP_STEP_UP_SECONDS` (`300`;
`0` turns it off). The admin goes to allauth's confirmation page and comes back; an action is then run again.

### Invites
Users › "Send invite" mails a one-time link with which the person chooses a password (`SUPERAPP_INVITE_DAYS`,
default `7`; a new invite cancels older ones). Create the user with "Password-based authentication: disabled" and
invite them; staff then set up their second factor at the first sign-in. The link works only while the account
still has the address it was sent to and is active; changing either cancels it. Opening the link shows a
"Continue" button (mail scanners don't use it up); continuing makes the token worthless and moves on to
`/accounts/invite/` without it, so a token in an access log opens nothing. Only the token's SHA-256 is stored.

### Roles and scoping
Optional, off until the project's settings turn them on. Both are built on Django's own permission system:
`user.has_perm()`, the admin and `permission_required` work as always.

**Roles.** An ordered list of roles, lowest first. Each role is a Django group that holds everything of the role
before it plus the permissions its patterns match (`"app_label.codename"`, shell-style wildcards), minus its `exclude`
patterns:
```python
SUPERAPP_ROLES = [
    {"key": "read_only", "name": _("Read only"), "permissions": ["*.view_*"], "exclude": ["mfa.*"]},
    {"key": "site_admin", "name": _("Site administrator"), "permissions": ["devices.*"], "scoped": True},
    {"key": "admin", "name": _("Administrator"), "permissions": ["devices.*", "authentication.*_user"]},
]
```

| Key | Default | Meaning |
|---|---|---|
| `key` | required | Stored in `User.role` (at most 64 characters). |
| `name` | the key | Shown in the admin; the group is named after it (in the source language) unless `group` is given. |
| `permissions` / `exclude` | `[]` | Patterns over every installed app's permissions; a new app's permissions follow without a change here. |
| `staff` | `True` | Accounts with the role reach the admin site (`is_staff`). |
| `scoped` | `False` | Accounts with the role work only on their own scopes (below). |
| `description` | `""` | One sentence on the Roles page. |

- After every `migrate` (and with `python manage.py sync_roles`; `--dry-run` shows the difference) each role's group
  holds exactly what is declared: a permission no longer declared is taken away, a renamed role renames its group,
  and the group of a role taken out of the list is removed with its permissions and members. Every account with the
  role is in its group, also one whose role was changed without `save()`.
- An account has one role (`User.role`, set on its page). Saving it keeps it in its role's group and out of every
  other role's group; other groups stay. The role decides `is_staff`; an account whose role is taken away loses it.
  `is_superuser` is not a role: superusers keep Django's meaning and only superusers make them.
- While roles are on, an admin gives roles only up to their own, never changes their own role or the role of an
  account above theirs, and only superusers give extra groups or single permissions (this closes the known issue
  below for projects with roles). A role's group is read only on the Groups page and can't be deleted.
- **Users › Roles** (`/portal/roles/`, needs `auth.view_group`) shows each role, its group, how many accounts hold it,
  and its permissions.

![Users › Roles](docs/screenshots/roles-overview.png)
![The role on an account's page](docs/screenshots/user-role.png)

**Scoping.** Limits accounts to their own scopes: sites, branches, customers, tenants, any one model of the project.
```python
SUPERAPP_SCOPE_MODEL = "sites.Site"
SUPERAPP_SCOPES_FOR_USER = "sites.scopes.for_user"  # optional, see below
SUPERAPP_SCOPE_PATHS = {"tickets.Ticket": ("customer__site",)}  # models the project can't edit
```
- An account's scopes come from `SUPERAPP_SCOPES_FOR_USER` (a function `user -> queryset or ids`), else from the
  scope model's classmethod `get_scopes_for_user(user)`, else multi-tenant's `get_tenants_for_user(user)`.
- Limited are all active accounts except superusers and the accounts whose role has `scoped` False; an account
  without a role is limited too. Inactive and anonymous accounts have no scope.
- Each model in a scope says where its scope is: `scope_path = "site"` on the model (a path through foreign keys, or a
  tuple of paths), `scope_path = None` for a model of no scope, or a line in `SUPERAPP_SCOPE_PATHS`. The scope model
  itself needs nothing. `manage.py check` reports a path that doesn't lead to the scope model (`authentication.E012`).
- `scoping.visible_to(queryset, user)`: the rows the account may view (the model permission and its scopes); a model
  that declares no scope raises `UndeclaredScopeError` instead of showing everything.
- `user.has_perm("devices.change_device", device)`: `ScopeBackend` (in `AUTHENTICATION_BACKENDS`) answers object
  checks with the model permission and the object's scope. It says nothing while scoping is off, so guardian's object
  permissions work as before.
- `scoping.ensure_may(user, "devices.change_device", device.site_id)` and `ensure_visible(Model, pks, user)`: a
  service's own check, `PermissionDenied` otherwise.
- `ScopedAdminMixin` (before `SuperAppModelAdmin` in the bases): the list shows only rows in scope (others answer "not
  found"), relation filters offer only values of those rows, choices of scoped models are limited to the account's,
  and a save that would put an object outside its scopes is refused.

![A scoped account sees only its sites' devices](docs/screenshots/scoped-device-list.png)

**With the multi-tenant component** the tenant model is the scope model: set `SUPERAPP_SCOPE_MODEL` to the model
`TENANT_MODEL` names. An account's scopes are then
the tenants `get_tenants_for_user` gives (one membership model, not two), and while a tenant is chosen in the switcher
the scope narrows to that tenant. multi-tenant keeps filtering its tenant-aware models by the current tenant; scoping
adds the object checks, the admin mixin and models that reach the tenant through a relation.

### Directory sign-in
Optional sign-in with the password of an Active Directory or other LDAP directory account. Off unless the project turns
it on, then off until an administrator enables the connection on **Users › Directory sign-in**; before that nothing
talks to a directory and local accounts sign in as always. The client is ldap3 (pure Python, no system libraries),
imported only when it is used.

| Setting | Default | Effect |
|---|---|---|
| `SUPERAPP_DIRECTORY_SIGN_IN` | `False` (the environment variable of the same name: `true`, `1`, `yes` or `on`) | `True` turns directory sign-in on and shows **Users › Directory sign-in**. Off, the page, its sidebar item and its URLs are gone (404), no directory is asked and directory accounts can't sign in in any way; a saved connection keeps its settings, and `manage.py check --database default` (also run by `migrate`) warns while it is enabled (`authentication.W030`). |

Turning it off later signs out every directory account at its next request, however it signed in (the directory
password, a passkey, a code by email, a social account), and refuses its API tokens (401); the audit trail records
`auth.directory_check` with the reason "off", as for a connection turned off. Local accounts are unaffected. The directory backend and its middleware
stay installed whether it is on or off: off, they ask no directory and only end those sessions.

![The directory connection](docs/screenshots/directory-connection.png)

| Setting | Meaning |
|---|---|
| Servers | One URL per line, tried in order. `ldaps://`, or `ldap://` with StartTLS; plain `ldap://` is refused unless `SUPERAPP_DIRECTORY_ALLOW_PLAIN = True` (a test directory on a developer's machine). |
| CA certificate | The CA of the servers' certificates (PEM); empty uses the system's trusted CAs. The certificate and the server's name are always checked. |
| Service account | A read-only account that finds users and groups. Its password may come from the environment instead: `SUPERAPP_DIRECTORY_BIND_PASSWORD`, which wins over the admin's value. |
| Users base DN, user filter | Where users are and how the typed email finds one: `{email}` is replaced, escaped. Default: `mail` or `userPrincipalName`. |
| Kind, groups base DN, nested groups | Active Directory (nested groups through `LDAP_MATCHING_RULE_IN_CHAIN`, or direct `memberOf`), or another directory with `groupOfNames`. |
| Timeout | Seconds to connect and for each answer (5). |
| Groups that may sign in | Directory group DNs and the role each gives (roles above); only members of a mapped group sign in, with the highest role of their groups. A group without a role lets its members sign in without one. |

![Groups that may sign in](docs/screenshots/directory-groups.png)

How a sign-in goes:
- The directory backend is first in `AUTHENTICATION_BACKENDS`. A local account's email never reaches the directory, and
  a directory account never signs in with a password stored here (`check_password` is False for it; no invites).
- The service account finds exactly one entry for the email, the password is checked by binding as that entry, then
  Active Directory's account state (disabled, expired, locked, password expired, or unreadable state attributes: all
  refused) and the groups. The first sign-in makes the account (`source` "directory", no usable password, names from
  `givenName` and `sn`); superusers are never directory accounts.
- An account belongs to the directory object it first signed in as (`objectGUID`, else `entryUUID`). Another object
  with the same email (deleted and made again, a reused mailbox) is refused. When it is the same person (a rehire, a
  domain migration), a superuser runs **Forget directory object** on the account: its passkeys are removed, its
  sessions end, and its next directory password sign-in ties it to the object that signs in then.
- A directory that is down, too slow or refuses the service account is a failed sign-in like a wrong password (never a
  500) and counts towards the account lockout; the log says why, and so does the health check `directory-sign-in`
  (`health.py`, shown by the health app on the Platform health page; 1 second per directory server). While
  directory sign-in is on, a failed sign-in that didn't ask the directory waits as long as the ones that did (the
  median of the last 20, at most 2 s), so the answer's time doesn't tell local emails from directory ones.

The directory stays the authority after the sign-in:
- A signed-in directory account is asked about again every 5 minutes; a "no" signs it out with the reason, a directory
  that can't be asked keeps the session and is asked again a minute later. Its role follows the directory.
- A directory account's API token (`Authorization: Token ...`, `TokenAuthenticationMiddleware`) answers the same way,
  at most every 5 minutes per account (the answer is kept in the cache): a "no" refuses its requests with 401 and the
  reason until it is asked again. While another request of the account asks, the directory's last answer (of the
  last hour) stands; without one the request gets 503 with `Retry-After: 1`. A directory that can't be asked keeps
  the last answer, and without one lets the requests through.
- A sign-in without the directory password (a passkey, a code by email, a social account) asks the directory first and
  works only for an account already tied to its directory object.
- The step-up before dangerous admin actions asks the directory too.

**Test connection** on the connection's page runs the saved settings step by step, optionally for one email: who it
finds, the account state, the mapped groups, and the role the person would get. Nobody signs in and nothing is saved.

![A passed test](docs/screenshots/directory-test-passed.png)
![A user in none of the mapped groups](docs/screenshots/directory-test-no-group.png)
![A directory account's Sign-in section](docs/screenshots/directory-account.png)

Audit events (with admin-portal 0.4 or later): `auth.directory_refused`, `auth.directory_other_object`,
`auth.directory_role_changed`, `auth.directory_check`, `auth.directory_object_forgotten`.

### Passkey answers
Every page that takes a passkey answer (adding a passkey, the second factor at sign-in, confirming, and the passkey
sign-in and sign-up when a project turns them on) reads the answer by its shape before fido2 and allauth parse it, and
counts failed tries by address. Nothing to configure: `MFA_FORMS` points allauth at this app's forms.

- **Shape first** (`passkey_read.py`). fido2 turns a number where base64url text belongs into that many zero bytes (an
  answer of 200 characters can ask for 300 MB) and reads nested CBOR by recursion. Answers over 16 KB are not parsed;
  every byte field must be text, the client data a JSON object with text `type`, `origin` and `challenge`, the CBOR at
  most 8 levels deep (counted, not left to the recursion limit). Anything else is refused like a wrong passkey, never
  an error page, and the log names the kind of error (nothing of the answer).
- **New keys.** A passkey that is added must have a key of a kind the page offered, an RSA key of 2048 to 8192 bits,
  and a key that can check a signature; the page says so in words otherwise.
- **Stored passkeys** are read the same way wherever allauth reads them (`passkey_stored.py`): a row that can't answer
  (stored before these checks, or by hand) is left out with a warning in the log, and the account's other passkeys
  keep working. The start stops with an error naming the function if a later allauth renamed what is replaced.
- **Failed tries count by address** (`passkey_tries.py`), against allauth's `login_failed` limit
  (`ACCOUNT_RATE_LIMITS`), never against the account lockout: anyone can name an account in a passkey answer. The
  passkey sign-in, which allauth doesn't limit, asks the address's limit before checking. Each failed try is an
  `auth.passkey_failed` audit event (with admin-portal 0.4 or later) with the page and the reason; while an address is
  over its limit only the first refusal in a window is written and the next event says how many followed.
- A project that sets its own form for one of these pages (`add_webauthn`, `signup_webauthn`, `authenticate_webauthn`,
  `reauthenticate_webauthn`, `login_webauthn`) subclasses this app's form for it; otherwise the check
  `authentication.W020` says that page skips the checks.

![Failed passkey tries in the audit trail](docs/screenshots/passkey-failed-audit.png)
![One failed try: the page and the reason](docs/screenshots/passkey-failed-event.png)

### Known issues
- Without roles, staff with the permission to change users can still give themselves other permissions or groups
  (Django's behaviour); only `is_superuser` is protected. With roles (above) only superusers give extra groups or
  permissions.

### Documentation
Run `django_superapp docs` to download the latest best practices.
