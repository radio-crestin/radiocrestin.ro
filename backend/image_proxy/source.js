// Fetches source images safely (SSRF guard). A source must match the allow-list
// (scheme + host + port + path prefix); its host must resolve only to public
// addresses; every redirect is checked again; images only, size- and time-limited
// (createSourceFetcher), or our bucket's media, streamed (createMediaFetcher).
//
// Allow-list: SOURCE_ALLOWLIST, URL prefixes separated by commas or spaces, e.g.
//   https://pictures.example.com/  https://*.cdn.example.com/  https://s3.example.com:8443/bucket/
// The port is the scheme's default unless the entry names one; "*." matches subdomains only.
// Empty = every source is refused.
//
// Egress proxy: HTTPS_PROXY / HTTP_PROXY (http:// only) -> every fetch is a CONNECT
// tunnel through it, by hostname (the proxy resolves and enforces its own list).
// NO_PROXY is ignored on purpose: sources are public hosts, never in-cluster ones.
// Without a proxy the connection is pinned to the addresses that passed the check.
const dns = require("node:dns");
const http = require("node:http");
const https = require("node:https");
const net = require("node:net");
const tls = require("node:tls");

const DEFAULT_PORTS = { "http:": 80, "https:": 443 };
const REDIRECT_STATUSES = new Set([301, 302, 303, 307, 308]);
const USER_AGENT = "radio-crestin-image-proxy";

// Never connect here: private, loopback, link-local (cloud metadata), CGNAT,
// documentation, benchmark, multicast, reserved, and IPv6 ranges that embed IPv4.
// IPv4-mapped IPv6 (::ffff:10.0.0.1) needs no rule: BlockList checks it against the IPv4 ones.
const BLOCKED_RANGES = [
  ["0.0.0.0", 8, "ipv4"], ["10.0.0.0", 8, "ipv4"], ["100.64.0.0", 10, "ipv4"],
  ["127.0.0.0", 8, "ipv4"], ["169.254.0.0", 16, "ipv4"], ["172.16.0.0", 12, "ipv4"],
  ["192.0.0.0", 24, "ipv4"], ["192.0.2.0", 24, "ipv4"], ["192.168.0.0", 16, "ipv4"],
  ["198.18.0.0", 15, "ipv4"], ["198.51.100.0", 24, "ipv4"], ["203.0.113.0", 24, "ipv4"],
  ["224.0.0.0", 4, "ipv4"], ["240.0.0.0", 4, "ipv4"],
  ["::", 127, "ipv6"], ["64:ff9b::", 96, "ipv6"],
  ["64:ff9b:1::", 48, "ipv6"], ["100::", 64, "ipv6"], ["2001::", 32, "ipv6"],
  ["2001:db8::", 32, "ipv6"], ["2002::", 16, "ipv6"], ["fc00::", 7, "ipv6"],
  ["fe80::", 10, "ipv6"], ["fec0::", 10, "ipv6"], ["ff00::", 8, "ipv6"],
];
const BLOCKED = new net.BlockList();
for (const [address, prefix, type] of BLOCKED_RANGES) BLOCKED.addSubnet(address, prefix, type);

// status + message: what the client gets; detail: only for our logs;
// cacheable: the answer will not change soon, so the CDN may keep it.
class SourceError extends Error {
  constructor(status, message, { cacheable = false, detail = "", host = "", refused = false } = {}) {
    super(message);
    this.status = status;
    this.cacheable = cacheable;
    this.detail = detail;
    this.host = host;
    this.refused = refused;
  }
}

// host: the origin that was refused (the redirect hop's, not the signed URL's), for the logs.
const refused = (detail, host = "") => new SourceError(403, "Source not allowed",
  { cacheable: true, detail, host, refused: true });

const ENTRY = /^(https?):\/\/(\*\.)?([a-z0-9.-]+)(?::(\d{1,5}))?(\/.*)?$/i;

function parseAllowlist(text) {
  return (text || "").split(/[\s,]+/).filter(Boolean).map((entry) => {
    const match = ENTRY.exec(entry);
    if (!match) throw new Error(`Bad SOURCE_ALLOWLIST entry: ${entry}`);
    const [, scheme, wildcard, host, port, path = "/"] = match;
    const protocol = `${scheme.toLowerCase()}:`;
    return {
      protocol,
      host: host.toLowerCase(),
      wildcard: Boolean(wildcard),
      port: port ? Number(port) : DEFAULT_PORTS[protocol],
      // Whole path segments only: "/bucket" must not match "/bucket-other".
      pathPrefix: path.endsWith("/") ? path : `${path}/`,
    };
  });
}

function portOf(url) {
  return url.port ? Number(url.port) : DEFAULT_PORTS[url.protocol];
}

function hostMatches(hostname, rule) {
  return rule.wildcard ? hostname.endsWith(`.${rule.host}`) : hostname === rule.host;
}

function isAllowedSource(url, rules) {
  return rules.some((rule) => url.protocol === rule.protocol && portOf(url) === rule.port
    && hostMatches(url.hostname, rule) && url.pathname.startsWith(rule.pathPrefix));
}

function isBlockedAddress(address) {
  const type = net.isIP(address) === 6 ? "ipv6" : "ipv4";
  return BLOCKED.check(address, type);
}

// The URL itself: allowed scheme, origin and path, no credentials.
function checkSourceUrl(raw, rules) {
  let url;
  try {
    url = new URL(raw);
  } catch {
    throw new SourceError(400, "Invalid URL");
  }
  if (!DEFAULT_PORTS[url.protocol]) throw refused(`scheme ${url.protocol}`, url.host);
  if (url.username || url.password) throw refused("credentials in URL", url.host);
  if (!isAllowedSource(url, rules)) throw refused(`not on the allow-list: ${url.origin}${url.pathname}`, url.host);
  return url;
}

function bareHostname(url) {
  return url.hostname.replace(/^\[|\]$/g, "");
}

// Every address the host resolves to must be public; returns them (for pinning).
async function publicAddresses(hostname, resolve) {
  const addresses = net.isIP(hostname)
    ? [{ address: hostname, family: net.isIP(hostname) }]
    : await resolve(hostname).catch(() => {
      throw new SourceError(502, "Origin fetch failed", { detail: `DNS lookup failed for ${hostname}` });
    });
  if (!addresses.length) throw new SourceError(502, "Origin fetch failed", { detail: `no address for ${hostname}` });
  const blocked = addresses.find((a) => isBlockedAddress(a.address));
  if (blocked) throw refused(`${hostname} resolves to private address ${blocked.address}`, hostname);
  return addresses;
}

// net.connect lookup that only ever hands out checked addresses (no DNS rebinding).
function pinnedLookup(resolve) {
  return (hostname, options, callback) => {
    publicAddresses(hostname, resolve).then((addresses) => {
      if (options.all) return callback(null, addresses);
      callback(null, addresses[0].address, addresses[0].family);
    }, callback);
  };
}

function parseProxy(raw) {
  if (!raw) return null;
  const proxy = new URL(raw);
  if (proxy.protocol !== "http:") throw new Error(`Egress proxy must be http://, got ${proxy.protocol}`);
  return proxy;
}

function openTunnel(proxy, url, signal) {
  const target = `${url.hostname}:${portOf(url)}`;
  const headers = { Host: target };
  if (proxy.username) {
    const login = `${decodeURIComponent(proxy.username)}:${decodeURIComponent(proxy.password)}`;
    headers["Proxy-Authorization"] = `Basic ${Buffer.from(login).toString("base64")}`;
  }
  return new Promise((resolve, reject) => {
    const req = http.request({
      host: proxy.hostname, port: proxy.port || 80, method: "CONNECT", path: target, headers, signal, agent: false,
    });
    req.once("connect", (res, socket) => {
      if (res.statusCode === 200) return resolve(socket);
      socket.destroy();
      const message = `egress proxy answered ${res.statusCode} for ${target}`;
      reject(res.statusCode === 403 ? refused(message, target) : new SourceError(502, "Origin fetch failed", { detail: message }));
    });
    req.once("error", reject);
    req.end();
  });
}

function tlsOptions(url) {
  const hostname = bareHostname(url);
  return net.isIP(hostname) ? { host: hostname } : { host: hostname, servername: hostname };
}

async function requestOnce(url, { proxy, resolve, signal, method = "GET", headers = {} }) {
  const addresses = await publicAddresses(bareHostname(url), resolve);
  const options = {
    method,
    host: bareHostname(url),
    port: portOf(url),
    path: `${url.pathname}${url.search}`,
    headers: { Accept: "image/*", ...headers, Host: url.host, "Accept-Encoding": "identity", "User-Agent": USER_AGENT },
    signal,
  };
  let client = url.protocol === "https:" ? https : http;
  if (proxy) {
    // No agent: Node then uses createConnection (our tunnel) for this one request.
    const socket = await openTunnel(proxy, url, signal);
    options.createConnection = () => (url.protocol === "https:" ? tls.connect({ ...tlsOptions(url), socket }) : socket);
    client = http;
  } else {
    options.agent = false; // a fresh connection, never a pooled one
    options.lookup = pinnedLookup(async () => addresses);
    Object.assign(options, url.protocol === "https:" ? { servername: tlsOptions(url).servername } : {});
  }
  return new Promise((resolve, reject) => {
    const req = client.request(options, resolve);
    req.once("error", reject);
    req.end();
  });
}

async function readBody(res, maxBytes) {
  const declared = Number(res.headers["content-length"] || 0);
  if (declared > maxBytes) throw new SourceError(413, "Image too large", { cacheable: true });
  const chunks = [];
  let size = 0;
  for await (const chunk of res) {
    size += chunk.length;
    if (size > maxBytes) {
      res.destroy();
      throw new SourceError(413, "Image too large", { cacheable: true });
    }
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

const TRANSIENT_4XX = new Set([408, 425, 429]);

function originError(status) {
  // The origin's own 5xx is a bad gateway for us, not our internal error.
  if (status < 400 || status >= 500) return new SourceError(502, `Origin answered ${status}`);
  // A missing or forbidden image stays so for a while: let the CDN keep the answer.
  return new SourceError(status, "Image not found", { cacheable: !TRANSIENT_4XX.has(status) });
}

function networkError(err) {
  if (err instanceof SourceError) return err;
  if (err.name === "AbortError" || err.name === "TimeoutError") return new SourceError(504, "Origin timeout");
  return new SourceError(502, "Origin fetch failed", { detail: err.code || err.message });
}

// Opens `raw` once it passed the allow-list and the address checks, following redirects
// that pass them too; resolves to the origin's answer (any status but a redirect).
async function openChecked(raw, { allowlist, proxy, resolve, signal, maxRedirects, method, headers }) {
  let url = checkSourceUrl(raw, allowlist);
  for (let redirects = 0; ; redirects++) {
    let res;
    try {
      res = await requestOnce(url, { proxy, resolve, signal, method, headers });
    } catch (err) {
      throw networkError(err);
    }
    const location = res.headers.location;
    if (!REDIRECT_STATUSES.has(res.statusCode) || !location) return res;
    res.resume();
    if (redirects >= maxRedirects) throw new SourceError(502, "Too many redirects");
    url = checkSourceUrl(new URL(location, url).href, allowlist);
  }
}

function createSourceFetcher({
  allowlist = [], proxy = null, resolve = (host) => dns.promises.lookup(host, { all: true }),
  timeoutMs = 10_000, maxBytes = 20 * 1024 * 1024, maxRedirects = 3,
} = {}) {
  return async function fetchSource(raw) {
    const signal = AbortSignal.timeout(timeoutMs);
    const res = await openChecked(raw, { allowlist, proxy, resolve, signal, maxRedirects });
    if (res.statusCode < 200 || res.statusCode >= 300) {
      res.resume();
      throw originError(res.statusCode);
    }
    const type = String(res.headers["content-type"] || "").toLowerCase();
    if (!type.startsWith("image/")) {
      res.resume();
      throw new SourceError(415, `Source is not an image (${type || "no content type"})`, { cacheable: true });
    }
    try {
      return await readBody(res, maxBytes);
    } catch (err) {
      throw networkError(err);
    }
  };
}

// Statuses a media request passes on: the file, a part of it, "unchanged" and "no such part".
const MEDIA_STATUSES = new Set([200, 206, 304, 416]);

// Media of our own bucket (playlists, video, sound): opened with the same checks as an
// image, but streamed, never read whole, so no size limit; the client's range and
// conditional headers go along. The origin must answer within `timeoutMs`, and the body
// may then stall for at most `idleMs` at a time.
function createMediaFetcher({
  allowlist = [], proxy = null, resolve = (host) => dns.promises.lookup(host, { all: true }),
  timeoutMs = 15_000, idleMs = 30_000, maxRedirects = 3,
} = {}) {
  return async function openMedia(raw, { method = "GET", headers = {} } = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(new DOMException("Origin timeout", "TimeoutError")), timeoutMs);
    let res;
    try {
      res = await openChecked(raw, {
        allowlist, proxy, resolve, signal: controller.signal, maxRedirects, method,
        headers: { ...headers, Accept: "*/*" },
      });
    } finally {
      clearTimeout(timer);
    }
    if (!MEDIA_STATUSES.has(res.statusCode)) {
      res.resume();
      throw originError(res.statusCode);
    }
    res.socket?.setTimeout(idleMs, () => res.destroy(new SourceError(504, "Origin timeout")));
    return res;
  };
}

function sourceOptionsFromEnv(env) {
  return {
    allowlist: parseAllowlist(env.SOURCE_ALLOWLIST),
    proxy: parseProxy(env.HTTPS_PROXY || env.https_proxy || env.HTTP_PROXY || env.http_proxy),
  };
}

module.exports = {
  SourceError, createMediaFetcher, createSourceFetcher, isAllowedSource, isBlockedAddress, parseAllowlist, pinnedLookup,
  sourceOptionsFromEnv,
};
