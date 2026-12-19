# Station owners, agreements and their answers

Who owns which stations, the agreement with each owner or producer, and what an answer does. Open it before
changing the owners, the agreements' API, or what an answer writes. Owners and producers answer in the admin,
on their own pages, now ([partner-portal.md](partner-portal.md)); the API below, which the website's old update page used, still
answers this release, deprecated.

## The model

- **`StationOwner`** (`station_owners`): the person or organisation that owns one or more stations.
  - `name`: what we call it (the main station's name at first); `email`: where we write to it (the update emails).
  - Its legal details: `owner_type`, `legal_name`, `tax_id`, `registration_number`, `address`, `country`,
    `rights_info`, and its representative (`representative_name`, `_role`, `_phone`). Private: never sent back by any
    API. `rights_info` is a line per licence or choice ("UCMR-ADA: nr. 123/2025", "Difuzăm doar conținut propriu",
    "Altele: …"; radio_crestin `widgets/rights.py`). The CUI, address and phone are optional, an organization's as a person's (2026-12-12); an organization names its representative and role. No representative's email since 2026-12-11 (migration 0096): the partner's login is the address; an
    answer keeps the email the old page asked for (evidence). `owner_type` is `organization` (a company, an association, a church: any legal entity,
    which names a representative) or `individual` (its own representative). Until 2026-12-11 it could also be
    `company`: owners were moved to `organization` (migration 0094); answers keep `company` as signed, shown as
    "Organization (company)", and an answer that still says it makes an organization.
  - Its **public contacts**, for the listeners of every one of its stations: `public_email`, `phone`, `whatsapp`.
- **`Stations.owner`**: each station has at most one owner. A station's own `email`, `phone` and `whatsapp`, when
  set, override the owner's: `/api/v1/stations` and GraphQL send the station's own value, else its owner's (same
  fields, same shape as before).
- **`Agreement.owner`**: a station agreement belongs to an owner (one link per owner, covering all its stations);
  a producer agreement has none, as before.

An owner's stations are its stations that are not disabled, ordered by `station_order`, then `title`. The first is
its **primary** station: what the old page format reads and writes.

## The page's API: `GET /api/v1/agreements/<code>/`

Everything it returned before stays, with the same meaning for the page already deployed (`values` holds the
primary station's public details). A station agreement adds `owner`, `stations` and `max_new_stations`:

```json
{
  "status": "opened",
  "kind": "station",
  "subject": {"title": "Aripi Spre Cer", "thumbnail_url": "https://…/aripi-spre-cer.png"},
  "values": {"name": "Aripi Spre Cer", "website": "…", "public_email": "…", "phone": "…", "whatsapp": "…",
             "facebook": "…", "stream_url": "…", "owner_type": "", "legal_name": "", "tax_id": "",
             "registration_number": "", "address": "", "country": "România", "rights_info": "",
             "representative_name": "", "representative_role": "", "representative_email": "",
             "representative_phone": "", "notes": "", "decline_reason": ""},
  "owner": {"name": "Aripi Spre Cer", "values": {"public_email": "contact@aripisprecer.ro", "phone": "", "whatsapp": ""}},
  "stations": [
    {"id": 12, "slug": "aripi-spre-cer", "title": "Aripi Spre Cer", "thumbnail_url": "https://…",
     "artwork": {"pending": false},
     "values": {"name": "Aripi Spre Cer", "website": "https://aripisprecer.ro", "facebook": "https://www.facebook.com/…",
                "stream_url": "https://…", "public_email": "", "phone": "", "whatsapp": ""},
     "remove": false}
  ],
  "max_new_stations": 5,
  "answer": {"decision": "accept", "at": "2026-12-10T10:00:00+00:00"},
  "artwork": {"pending": false},
  "consents": [{"key": "rights", "text": "…"}, {"key": "terms", "text": "…"}],
  "terms": {"version": "2026-12-09", "url": "…", "privacy_url": "…", "operator": "…", "contact_email": "…"}
}
```

- `owner.values`: the owner's public contacts. Before anyone answered and while the owner has none, the most
  common value among its stations.
- `stations[].values.public_email|phone|whatsapp`: the station's **own** contacts; `""` means it uses the owner's.
- After an answer, the values come from it (public details only, as before); the owner's legal details and the
  representative always start empty (`values`), for privacy.

## Answering: `POST /api/v1/agreements/<code>/`

`multipart/form-data`, no custom headers (a simple CORS request). Unchanged: `decision` (`accept` | `decline`),
`consents` (once per ticked key), `session_id`, `notes`, `decline_reason`, the owner's legal fields and the
representative's (`owner_type`, `legal_name`, `tax_id`, `registration_number`, `address`, `country`,
`rights_info`, `representative_name`, `representative_role`, `representative_email` (optional since 2026-12-11; kept in
the answer only), `representative_phone`).

**The new format** is the one that sends `stations`: the ids the page showed, comma-separated (`"12,13,14"`).

| Field | What |
|---|---|
| `owner-public_email`, `owner-phone`, `owner-whatsapp` | The owner's public contacts (optional). |
| `station-<id>-name` | The station's name (required to accept). |
| `station-<id>-website`, `station-<id>-facebook` | Optional. |
| `station-<id>-stream_url` | Its live stream, a web address (required to accept). |
| `station-<id>-public_email`, `station-<id>-phone`, `station-<id>-whatsapp` | Its own contacts; empty: the owner's. |
| `station-<id>-artwork` (file) or `station-<id>-artwork_keep=1` | A new logo (square PNG from the editor), or keep the new logo sent before. |
| `station-<id>-remove=1` | Take this station out of Radio Creștin. Its other fields are ignored and not checked; the answer keeps the station's details as they are now. "Review changes" lists it ("Take it out"), and applying it disables the station. The page's GET then returns that station with `"remove": true` (from the last answer), so the page starts it removed. |
| `new-<n>-…`, n = 0 … `max_new_stations`-1 | A station to add, with the contact form's new-station fields: `station_name` (required), `website`, `listen_url` (one of the two required), `description`, `denomination` (required), `denomination_other` (required when `other`), `mission`, `station_email`, `facebook_url`, `note`; file `new-<n>-logo`. |

Rules: the same checks as before per field (emails, web addresses, phones of 6–15 digits, a Facebook page's
address); the new stations' as on the contact page (`/contact/radio-nou/`). A decline needs only the
representative's name (and keeps nothing else; an email sent too is kept in the answer). Ids that are not the owner's stations are ignored.

Errors: `400 {"status": "invalid", "errors": {field: code}}` with the field names above (`owner-phone`,
`station-12-stream_url`, `new-0-station_name`, `station-12-artwork`, `new-0-logo`, `consent_rights`, …). Codes
as before, plus the contact form's for new stations (`need_website_or_listen_url`, `unsupported_image`, …).
`200` returns the page's data, as GET does.

**The old format** (no `stations`): the top-level `name`, `website`, `public_email`, `phone`, `whatsapp`,
`facebook`, `stream_url`, `artwork` / `artwork_keep` are the primary station's, as the page deployed today sends
them.

## The logos: `GET /api/v1/agreements/<code>/artwork/?v=current|pending&station=<id>`

The station's current logo or the new one sent before (with CORS, for the editor's canvas). Without `station`:
the primary station's (the old page).

## Server-side rendering

Retired with the website's update page: [retired-website-update-page.md](retired-website-update-page.md).

## What an answer does

- **Accept**: the owner's legal details and representative go into the owner record at once (they are never
  shown). The public details, the owner's public contacts and each station's, wait for an admin's review
  ("Review changes" on the owner). The partner portal also sends a station's description, its button's text and
  link and its RSS feed (`agreements.STATION_DESCRIPTION_FIELDS`, `AgreementAnswerStation` since 2026-12-12; the
  website's page never did): reviewed the same way, and, as the site, an empty one changes nothing. Each new station becomes a "New station" contact message linked to the
  owner, which an admin turns into a station.
- **Decline**: every station of the owner is removed from every app and the website (`Stations.platforms`).
