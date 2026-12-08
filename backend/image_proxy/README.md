# Image proxy (cdn.radiocrestin.ro)

Resizes and converts the images the API names, and streams our bucket's media files (the TV
fireplace's HLS, video and sound), behind Cloudflare's cache. Open it to change how
cdn.radiocrestin.ro serves an image; it is deployed from bringes-infrastructure
(`environments/radio_crestin_production/config/image_proxy.yaml`).

Three kinds of URL:

- **By path**, for every file of our public bucket: `https://cdn.radiocrestin.ro/thumbnails/<sha256>.webp?w=250&f=webp`
  reads `BUCKET_BASE_URL` + `thumbnails/<sha256>.webp`. No signature: the bucket holds only our own
  public files. The backend builds these (`api/superapp/apps/radio_crestin/utils/cdn_proxy.py`).
- **Signed**, for an image still on another site: `/?url=<source>&sig=<HMAC-SHA256 of url>&w=…`.
  The backend copies such images into the bucket within seconds of first seeing them
  (`services/thumbnail_copies.py`), so this is only the gap before the copy exists.

- **Media by path**, a file of our public bucket whose extension is `.m3u8`, `.mp4`, `.m4s`, `.m4a`, `.aac`,
  `.mp3` or `.vtt`: `https://cdn.radiocrestin.ro/background-videos/fireplace-embers/<version>/master.m3u8`.
  Streamed as it is with its type, never read whole: byte ranges (206), `If-None-Match` (304) and `HEAD`
  pass through, and every answer but an error is `public, max-age=31536000, immutable`, so a changed file
  must get a new path (a new version folder).

Parameters (images): `w`, `h` (fit inside, never enlarged, at most 3840: the TVs' 4K backgrounds), `f` (`webp`, `avif`, `jpeg`, `png`),
`q` (1–100, default 80), `max_age` (the browser's cache time; Cloudflare keeps a year). When one is
repeated, the last wins (app versions that cast append `&w=480&f=jpeg`).

Env: `CDN_SIGNING_SECRET` (required), `BUCKET_BASE_URL` (ends with `/`, must be on the allow-list),
`SOURCE_ALLOWLIST`, `HTTPS_PROXY`. Fetch limits and the SSRF guard: `source.js`.

Test: `npm install && npm test`.
