# Image proxy (cdn.radiocrestin.ro)

Resizes and converts the images the API names, behind Cloudflare's cache. Open it to change how
cdn.radiocrestin.ro serves an image; it is deployed from bringes-infrastructure
(`environments/radio_crestin_production/config/image_proxy.yaml`).

Two kinds of URL:

- **By path**, for every file of our public bucket: `https://cdn.radiocrestin.ro/thumbnails/<sha256>.webp?w=250&f=webp`
  reads `BUCKET_BASE_URL` + `thumbnails/<sha256>.webp`. No signature: the bucket holds only our own
  public files. The backend builds these (`api/superapp/apps/radio_crestin/utils/cdn_proxy.py`).
- **Signed**, for an image still on another site: `/?url=<source>&sig=<HMAC-SHA256 of url>&w=…`.
  The backend copies such images into the bucket within seconds of first seeing them
  (`services/thumbnail_copies.py`), so this is only the gap before the copy exists.

Parameters: `w`, `h` (fit inside, never enlarged, at most 2048), `f` (`webp`, `avif`, `jpeg`, `png`),
`q` (1–100, default 80), `max_age` (the browser's cache time; Cloudflare keeps a year). When one is
repeated, the last wins (app versions that cast append `&w=480&f=jpeg`).

Env: `CDN_SIGNING_SECRET` (required), `BUCKET_BASE_URL` (ends with `/`, must be on the allow-list),
`SOURCE_ALLOWLIST`, `HTTPS_PROXY`. Fetch limits and the SSRF guard: `source.js`.

Test: `npm install && npm test`.
