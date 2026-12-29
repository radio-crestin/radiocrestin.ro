# Django SuperApp - Email

Email for a SuperApp: mailboxes that send and receive through connectors, an inbox in the admin, and the
`EMAIL_BACKEND` every email of the platform goes through. Open it to install the app or set up a mailbox.

## What it does

- **Mailboxes with connectors.** Each mailbox sends through **Telnyx** or **SMTP** and receives through
  **Telnyx**, **IMAP** or nothing. A mailbox can forward every email it receives to other addresses.
  A Telnyx mailbox also receives every inbox on its domain that is no other mailbox's: with catch-all on,
  Telnyx makes one inbox per new address (hello@, info@…), and replies to that mail still come from the mailbox.
- **Answering from the forward**: each forward ends with "Your reply to this email will be sent to <sender> from
  <mailbox>", and replying to it sends the answer to the sender in the mailbox's name (not from the replier's
  address), in the sender's conversation. Only a reply
  from an address the email was forwarded to, quoting the forward's Message-ID, is sent on; only the text
  above the quote goes, with the attached files (`services/relay.py`).
- **An inbox in the admin** (Email → Inbox), drawn by admin_portal's theme like the admin's other lists and
  record pages (`admin/thread.py`): the folders (Inbox, Drafts, Sent, Archive, Spam) are the list's views, the
  title names the current one; the theme's search, table and bulk bar (Archive or Move to Inbox, Report spam,
  Mark as read/unread); "Compose" is the page's primary button. A conversation is a record page: its subject
  as the title, the way back to its folder in the crumb, a card per email and a band to reply, reply all or
  forward, its details and people in the rail, its moves in the header. Opening a conversation reads it (not
  the browser's prefetch). Composing is a page of the theme's. Needs the `admin_portal` app (every SuperApp
  host has it).
- **The platform's mail.** `send_mail()` and `EmailMessage(...).send()` anywhere are stored in the sender's
  mailbox (by address, else the default one), sent by its connector, and show in Sent. The header
  `X-Email-Private: 1` marks sign-in codes and links: never shown, deleted once sent. With `DEBUG` on,
  mail no mailbox can send (none, or no key) goes to `SUPERAPP_EMAIL_FALLBACK_BACKEND` (the console); in
  production it raises, so a sign-in code never lands in a log.
- **`email_received`** (`superapp.apps.email.signals`) fires once per email stored.

## Safety

- Received HTML is shown only when an email has no plain text, reduced to bold, italic, paragraphs, lists,
  quotes and links (no scripts, styles, images, frames or forms). Written mail keeps bold and italic.
- Attachments are stored as opaque bytes under random names, never opened or converted. Only bytes that are
  a PNG, JPEG, GIF or WebP show inline; every other file downloads, with `nosniff` and a sandbox CSP.
- Telnyx webhooks are read only with a valid Ed25519 signature less than 5 minutes old, and a received mail
  is never taken from the webhook: it only starts a sync that reads the mail from the Telnyx API.
- Bodies and files of received mail are fetched only over https from Telnyx's hosts (`telnyx.com`,
  `telnyxstorage.com`, `telnyxcloudstorage.com`), without redirects and within size limits.

## Install

```bash
cd my_superapp/superapp/apps
django_superapp bootstrap-app --template-repo https://github.com/django-superapp/django-superapp-email ./email
cd ../../ && python manage.py migrate
```

Environment:

| Variable | What for |
|---|---|
| `TELNYX_API_KEY` | Sending, and reading Telnyx inboxes |
| `TELNYX_API_URL` | Where those calls go: `https://api.telnyx.com/v2` if empty, or a proxy that takes the same calls (https only) |
| `TELNYX_PUBLIC_KEY` | Checking webhook signatures (Mission Control → Keys & Credentials → Public Key) |
| `SUPERAPP_EMAIL_STORAGE` | Where attachments go: a `STORAGES` alias or a callable's dotted path (default storage if empty) |

## Set up a Telnyx mailbox

1. In Telnyx, verify the domain with inbound on (its MX points to Telnyx) and create the inbox address.
2. Create the mailbox and point the domain's webhook here:

```bash
python manage.py email_mailbox contact@mail.example.org --name "Example" --sending telnyx \
    --receiving telnyx --forward-to me@example.com --default
python manage.py telnyx_email_webhook mail.example.org https://example.org/email/webhooks/telnyx/
python manage.py sync_emails   # fetches what already arrived; Celery beat repeats it every 2 minutes
```

Celery runs the syncs, the forwarding and the retries (`tasks.py`).

Give the app a key that can do only this: a Telnyx API key with a scope (IAM enabled) of `email.send`,
`email_inbox.list`, `email_inbox.create`, `email_inbox_message.list`, `email_draft.create_reply` and
`email_draft.send`. Setting up the domain's webhook (`telnyx_email_webhook`) needs a broader key, once.

Or give it no Telnyx key at all: set `TELNYX_API_URL` to a proxy that holds the key and takes Telnyx's calls
(e.g. `https://email-api.example.com/v2`), and `TELNYX_API_KEY` to the key the proxy gave this app. The proxy
must allow every inbox the mailbox receives, or their mail is not read. Webhooks still come from Telnyx, so
`TELNYX_PUBLIC_KEY` stays Telnyx's; run `telnyx_email_webhook` straight against Telnyx, with its own key.

## Upgrading from 0.0.x

`EmailAddress` is now `Mailbox` (migration 0005 renames it and keeps the data). IMAP IDLE is gone: IMAP
mailboxes are polled every 2 minutes. The old `post_save` that sent every new outgoing email is gone too:
send with `services.outbox.deliver()` or Django's mail functions.
