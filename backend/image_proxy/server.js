const http = require("node:http");
const crypto = require("node:crypto");
const sharp = require("sharp");
const { createSourceFetcher, isAllowedSource, sourceOptionsFromEnv } = require("./source");

const PORT = parseInt(process.env.PORT || "3000", 10);

// Supported output formats
const FORMATS = new Set(["webp", "avif", "jpeg", "png"]);
const DEFAULT_FORMAT = "webp";
const DEFAULT_QUALITY = 80;
const MAX_WIDTH = 2048;
const MAX_HEIGHT = 2048;
// A broken source image stays broken: let the CDN keep the error for a while.
const BAD_SOURCE_MAX_AGE = 3600;
// Decode truncated or slightly damaged images the way browsers do
// (missing data is filled in) instead of failing on the first libvips warning.
// Pixel cap: a small file must not decode into gigabytes (decompression bomb).
const SHARP_INPUT = { failOn: "none", limitInputPixels: 25_000_000 };

// Path mode: /<key> names an object of our own bucket (BUCKET_BASE_URL + key). Each
// segment: letters, digits, "-", "_", ".", "~" and %-escapes, never starting with ".";
// once decoded, no empty, "." or ".." segment, backslash or control character.
const OBJECT_KEY = /^[A-Za-z0-9_~%-][A-Za-z0-9._~%-]*(\/[A-Za-z0-9_~%-][A-Za-z0-9._~%-]*)*$/;
const MAX_KEY_LENGTH = 512;

// ---------- helpers ----------

function verifyHmac(secret, url, signature) {
  const expected = crypto
    .createHmac("sha256", secret)
    .update(url)
    .digest("hex");
  return crypto.timingSafeEqual(
    Buffer.from(expected, "hex"),
    Buffer.from(signature, "hex")
  );
}

// The last value of a repeated parameter: app versions that cast append `&w=480&f=jpeg`
// to a URL that already names a width and format, meaning to override them.
function lastParam(searchParams, name) {
  const values = searchParams.getAll(name);
  return values.length ? values[values.length - 1] : null;
}

function parseParams(searchParams) {
  const url = searchParams.get("url");
  const sig = searchParams.get("sig");
  const w = parseInt(lastParam(searchParams, "w") || "0", 10) || 0;
  const h = parseInt(lastParam(searchParams, "h") || "0", 10) || 0;
  let f = (lastParam(searchParams, "f") || "").toLowerCase();
  const q = parseInt(lastParam(searchParams, "q") || String(DEFAULT_QUALITY), 10);
  const maxAge = parseInt(lastParam(searchParams, "max_age") || "0", 10) || 0;

  if (f && !FORMATS.has(f)) f = "";

  return {
    url,
    sig,
    width: Math.min(Math.max(w, 0), MAX_WIDTH),
    height: Math.min(Math.max(h, 0), MAX_HEIGHT),
    format: f || "",
    quality: Math.min(Math.max(q, 1), 100),
    maxAge: Math.min(Math.max(maxAge, 0), 31536000), // cap at 1 year
  };
}

// The object of our bucket that `pathname` names, or null for a path that names none.
function bucketObjectUrl(bucketBaseUrl, pathname) {
  const key = pathname.slice(1);
  if (key.length > MAX_KEY_LENGTH || !OBJECT_KEY.test(key)) return null;
  let decoded;
  try {
    decoded = decodeURIComponent(key);
  } catch {
    return null;
  }
  const segments = decoded.split("/");
  if (/[\\\u0000-\u001f\u007f]/.test(decoded) || segments.some((s) => s === "" || s === "." || s === "..")) {
    return null;
  }
  return `${bucketBaseUrl}${key}`;
}

// The source image a request names: a signed `?url=` on "/", else an object of our
// bucket by its path, unsigned (the bucket holds only our own public files).
// { url } or { status, message }.
function requestedSource(pathname, params, { signingSecret, bucketBaseUrl }) {
  if (pathname === "/") {
    if (!params.url || !params.sig) return { status: 400, message: "Missing 'url' or 'sig' parameter" };
    try {
      if (verifyHmac(signingSecret, params.url, params.sig)) return { url: params.url };
    } catch {
      // A signature of the wrong length: as invalid as a wrong one.
    }
    return { status: 403, message: "Invalid signature" };
  }
  const url = bucketBaseUrl ? bucketObjectUrl(bucketBaseUrl, pathname) : null;
  return url ? { url } : { status: 404, message: "Not found" };
}

function sendError(res, status, message, cacheControl = "no-store") {
  res.writeHead(status, {
    "Content-Type": "text/plain",
    "Cache-Control": cacheControl,
  });
  res.end(message);
}

function contentTypeFor(format) {
  const map = { webp: "image/webp", avif: "image/avif", jpeg: "image/jpeg", png: "image/png" };
  return map[format] || "image/webp";
}

// ---------- image processing ----------

// Only these formats reach libvips: its other loaders (SVG, PDF, TIFF, CSV, ...)
// are attack surface we do not need. Checked by magic bytes, not by the origin's word.
function isAllowedImage(buffer) {
  const starts = (bytes, offset = 0) => buffer.subarray(offset, offset + bytes.length).equals(Buffer.from(bytes));
  return starts([0xff, 0xd8, 0xff]) // JPEG
    || starts([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]) // PNG
    || starts([0x47, 0x49, 0x46, 0x38]) // GIF8
    || (starts([0x52, 0x49, 0x46, 0x46]) && starts([0x57, 0x45, 0x42, 0x50], 8)) // RIFF....WEBP
    || (starts([0x66, 0x74, 0x79, 0x70], 4) && /^(avif|avis|heic|heix|mif1)$/.test(buffer.toString("latin1", 8, 12))); // ftyp
}

// Throws when the source is not a readable image (corrupt header, HTML page, ...).
async function readSourceFormat(buffer) {
  if (!isAllowedImage(buffer)) throw new Error("not a JPEG, PNG, GIF, WebP or AVIF file");
  const meta = await sharp(buffer, SHARP_INPUT).metadata();
  return meta.format;
}

async function processImage(buffer, { width, height, format, quality }, sourceFormat) {
  let pipeline = sharp(buffer, SHARP_INPUT);

  // Resize if requested
  if (width || height) {
    pipeline = pipeline.resize({
      width: width || undefined,
      height: height || undefined,
      fit: "inside",
      withoutEnlargement: true,
    });
  }

  // Determine output format: use requested, or detect from source, fallback to webp
  let outputFormat = format;
  if (!outputFormat) {
    outputFormat = FORMATS.has(sourceFormat) ? sourceFormat : DEFAULT_FORMAT;
  }

  pipeline = pipeline.toFormat(outputFormat, { quality });

  const outputBuffer = await pipeline.toBuffer();
  return { buffer: outputBuffer, format: outputFormat };
}

// ---------- server ----------

const ONE_YEAR = 31536000;

const BAD_SOURCE_CACHE = `public, max-age=${BAD_SOURCE_MAX_AGE}, s-maxage=${BAD_SOURCE_MAX_AGE}`;

// signingSecret: HMAC key shared with the backend (required: an empty key would
// let anyone sign). fetchSource: the SSRF-guarded fetcher from ./source.
// bucketBaseUrl: where path mode reads objects (ends with "/"; it must be on the
// allow-list too); without it every path but "/" is 404.
function createServer({ signingSecret, fetchSource, bucketBaseUrl = "" }) {
  if (!signingSecret) throw new Error("CDN_SIGNING_SECRET is required");
  if (bucketBaseUrl && !bucketBaseUrl.endsWith("/")) throw new Error("BUCKET_BASE_URL must end with /");

  return http.createServer(async (req, res) => {
    // Health check
    if (req.url === "/health") {
      res.writeHead(200, { "Content-Type": "text/plain" });
      return res.end("ok");
    }

    // Only GET
    if (req.method !== "GET") {
      return sendError(res, 405, "Method not allowed");
    }

    const parsed = new URL(req.url, `http://localhost:${PORT}`);
    const params = parseParams(parsed.searchParams);

    const requested = requestedSource(parsed.pathname, params, { signingSecret, bucketBaseUrl });
    if (!requested.url) return sendError(res, requested.status, requested.message);

    // Fetch origin (allow-list, public addresses only, limits: ./source.js)
    let source;
    try {
      source = await fetchSource(requested.url);
    } catch (err) {
      // Refusals at warn with the refused host: a new image source shows up in the logs.
      if (err.refused) console.warn(`${err.message}: host=${err.host || "-"} ${err.detail} url=${requested.url}`);
      else if (err.detail) console.error(`${err.message}: ${err.detail} url=${requested.url}`);
      return sendError(res, err.status || 502, err.message, err.cacheable ? BAD_SOURCE_CACHE : "no-store");
    }

    let sourceFormat;
    try {
      sourceFormat = await readSourceFormat(source);
    } catch (err) {
      console.error(`Bad source image: ${err.message} url=${requested.url}`);
      return sendError(res, 422, "Source is not a valid image", BAD_SOURCE_CACHE);
    }

    // Process
    try {
      const result = await processImage(source, params, sourceFormat);

      // Cache headers
      // Server-side: always immutable + long TTL
      // Client-side: configurable via max_age param (defaults to server TTL)
      const serverMaxAge = ONE_YEAR;
      const clientMaxAge = params.maxAge || serverMaxAge;

      res.writeHead(200, {
        "Content-Type": contentTypeFor(result.format),
        "Cache-Control": `public, max-age=${clientMaxAge}, s-maxage=${serverMaxAge}, immutable`,
        "Access-Control-Allow-Origin": "*",
        "Vary": "Accept",
      });
      res.end(result.buffer);
    } catch (err) {
      console.error(`Processing error: ${err.message} url=${requested.url}`);
      return sendError(res, 500, "Processing failed");
    }
  });
}

if (require.main === module) {
  const sourceOptions = sourceOptionsFromEnv(process.env);
  if (!sourceOptions.allowlist.length) console.warn("SOURCE_ALLOWLIST is empty: every source is refused");
  const bucketBaseUrl = process.env.BUCKET_BASE_URL || "";
  if (bucketBaseUrl && !isAllowedSource(new URL(bucketBaseUrl), sourceOptions.allowlist)) {
    console.warn("BUCKET_BASE_URL is not on SOURCE_ALLOWLIST: every path is refused");
  }
  const server = createServer({
    signingSecret: process.env.CDN_SIGNING_SECRET,
    fetchSource: createSourceFetcher(sourceOptions),
    bucketBaseUrl,
  });
  server.listen(PORT, "0.0.0.0", () => {
    console.log(`Image proxy listening on :${PORT} (${sourceOptions.allowlist.length} allowed sources, `
      + `egress proxy ${sourceOptions.proxy ? "on" : "off"}, bucket ${bucketBaseUrl || "off"})`);
  });
}

module.exports = { createServer };
