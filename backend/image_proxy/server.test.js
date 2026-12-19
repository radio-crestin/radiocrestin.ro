const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const http = require("node:http");
const net = require("node:net");
const crypto = require("node:crypto");
const sharp = require("sharp");

const { createServer } = require("./server");
const {
  createMediaFetcher, createSourceFetcher, isBlockedAddress, parseAllowlist, pinnedLookup,
} = require("./source");

const SECRET = "test-secret";
const ALLOWLIST = "http://images.test/, http://*.cdn.test/ http://images.test:8500/bucket/ http://127.0.0.1/";

// Fake DNS: *.test names resolve to a public address unless listed here.
const DNS = {
  "private.cdn.test": "10.0.0.5",
  "metadata.cdn.test": "169.254.169.254",
  "loopback.cdn.test": "127.0.0.1",
  "v6loop.cdn.test": "::1",
  "ula.cdn.test": "fd00::1",
};

const files = {};
const closers = [];
let originPort;
let tunnelled = []; // CONNECT targets the fake egress proxy saw
let egressProxyUrl;
let originSaw = {}; // the last request's headers at the origin

function listen(srv) {
  closers.push(() => {
    srv.closeAllConnections();
    srv.close();
  });
  return new Promise((resolve) => srv.listen(0, "127.0.0.1", () => resolve(srv.address().port)));
}

async function fakeResolve(host) {
  const address = DNS[host] || "93.184.216.34";
  return [{ address, family: net.isIP(address) }];
}

function sign(url) {
  return crypto.createHmac("sha256", SECRET).update(url).digest("hex");
}

const BUCKET = "http://images.test:8500/bucket/";

async function startImageProxy(options = {}, { bucketBaseUrl = BUCKET } = {}) {
  const shared = { allowlist: parseAllowlist(ALLOWLIST), proxy: new URL(egressProxyUrl), resolve: fakeResolve };
  const fetchSource = createSourceFetcher({ ...shared, ...options });
  const openMedia = createMediaFetcher(shared);
  const port = await listen(createServer({ signingSecret: SECRET, fetchSource, openMedia, bucketBaseUrl }));
  return `http://127.0.0.1:${port}`;
}

let proxyUrl;

async function get(source, base = proxyUrl) {
  return fetch(`${base}/?url=${encodeURIComponent(source)}&sig=${sign(source)}&w=250&f=webp`);
}

// The bucket's answer to a media request: ranges, an ETag, HEAD, its own content type.
function serveMediaLikeS3(req, res, body) {
  const etag = '"v1"';
  const headers = {
    "Content-Type": "binary/octet-stream", ETag: etag, "Last-Modified": "Tue, 08 Dec 2026 14:02:42 GMT",
    "Accept-Ranges": "bytes",
  };
  if (req.headers["if-none-match"] === etag) {
    res.writeHead(304, { ETag: etag });
    return res.end();
  }
  const range = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range || "");
  if (range) {
    const start = Number(range[1]);
    const end = range[2] ? Math.min(Number(range[2]), body.length - 1) : body.length - 1;
    if (start >= body.length) {
      res.writeHead(416, { "Content-Range": `bytes */${body.length}` });
      return res.end();
    }
    const part = body.subarray(start, end + 1);
    res.writeHead(206, { ...headers, "Content-Length": part.length, "Content-Range": `bytes ${start}-${end}/${body.length}` });
    return res.end(req.method === "HEAD" ? undefined : part);
  }
  res.writeHead(200, { ...headers, "Content-Length": body.length });
  return res.end(req.method === "HEAD" ? undefined : body);
}

before(async () => {
  const jpeg = await sharp({ create: { width: 400, height: 400, channels: 3, background: "#3366cc" } })
    .jpeg({ quality: 90 })
    .toBuffer();
  files["/good.jpg"] = jpeg;
  files["/bucket/good.jpg"] = jpeg;
  files["/truncated.jpg"] = jpeg.subarray(0, Math.floor(jpeg.length * 0.6));
  files["/garbage.jpg"] = Buffer.from("oops");
  files["/html.jpg"] = Buffer.from("<html><body>Not here</body></html>");
  files["/image.svg"] = Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>');
  files["/big.jpg"] = Buffer.alloc(200_000, 1);
  files["/bucket/fire/master.m3u8"] = Buffer.from("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1000\nclip.m3u8\n");
  files["/bucket/fire/clip.mp4"] = Buffer.from(Array.from({ length: 300_000 }, (_, i) => i % 251));

  const origin = http.createServer((req, res) => {
    const redirects = {
      "/to-good": "http://images.test/good.jpg",
      "/to-elsewhere": "http://elsewhere.test/good.jpg",
      "/to-private": "http://private.cdn.test/good.jpg",
      "/to-metadata-ip": "http://169.254.169.254/latest/meta-data/",
      "/loop": "/loop",
    };
    if (redirects[req.url]) {
      res.writeHead(302, { Location: redirects[req.url] });
      return res.end();
    }
    if (req.url === "/broken-origin.jpg") {
      res.writeHead(500);
      return res.end();
    }
    if (req.url === "/hang.jpg") return; // never answers
    if (req.url === "/page.html") {
      res.writeHead(200, { "Content-Type": "text/html" });
      return res.end("<html></html>");
    }
    if (req.url === "/chunked-big.jpg") {
      res.writeHead(200, { "Content-Type": "image/jpeg" }); // no Content-Length
      res.write(Buffer.alloc(100_000));
      return res.end(Buffer.alloc(100_000));
    }
    originSaw = req.headers;
    if (/\.(m3u8|mp4)$/.test(req.url) && files[req.url]) return serveMediaLikeS3(req, res, files[req.url]);
    const body = files[req.url];
    if (!body) {
      res.writeHead(404);
      return res.end();
    }
    res.writeHead(200, { "Content-Type": req.url.endsWith(".svg") ? "image/svg+xml" : "image/jpeg" });
    res.end(body);
  });
  originPort = await listen(origin);

  // Fake egress proxy: tunnels *.test names to the origin, refuses everything else.
  const egress = http.createServer();
  egress.on("connect", (req, socket) => {
    tunnelled.push(req.url);
    if (!/^[a-z0-9.-]+\.test:\d+$/.test(req.url)) {
      return socket.end("HTTP/1.1 403 Forbidden\r\n\r\n");
    }
    const upstream = net.connect(originPort, "127.0.0.1", () => {
      socket.write("HTTP/1.1 200 Connection established\r\n\r\n");
      upstream.pipe(socket).pipe(upstream);
    });
    upstream.on("error", () => socket.destroy());
    socket.on("error", () => upstream.destroy());
  });
  egressProxyUrl = `http://127.0.0.1:${await listen(egress)}`;
  proxyUrl = await startImageProxy();
});

after(() => closers.forEach((close) => close()));

// ---------- images ----------

test("resizes a valid image", async () => {
  const res = await get("http://images.test/good.jpg");
  assert.equal(res.status, 200);
  const meta = await sharp(Buffer.from(await res.arrayBuffer())).metadata();
  assert.equal(meta.format, "webp");
  assert.equal(meta.width, 250);
});

test("serves a truncated JPEG instead of failing", async () => {
  const res = await get("http://images.test/truncated.jpg");
  assert.equal(res.status, 200);
});

for (const path of ["/garbage.jpg", "/html.jpg", "/image.svg"]) {
  test(`answers 422, cacheable, for an unreadable or unsupported source ${path}`, async () => {
    const res = await get(`http://images.test${path}`);
    assert.equal(res.status, 422);
    assert.match(res.headers.get("cache-control"), /s-maxage=\d+/);
  });
}

test("passes the origin's 404 through, cacheable", async () => {
  const res = await get("http://images.test/missing.jpg");
  assert.equal(res.status, 404);
  assert.match(res.headers.get("cache-control"), /s-maxage=\d+/);
});

test("answers 502 when the origin itself fails", async () => {
  const res = await get("http://images.test/broken-origin.jpg");
  assert.equal(res.status, 502);
});

test("rejects a bad signature", async () => {
  const source = "http://images.test/good.jpg";
  const res = await fetch(`${proxyUrl}/?url=${encodeURIComponent(source)}&sig=${"0".repeat(64)}`);
  assert.equal(res.status, 403);
});

test("refuses to start without a signing secret", () => {
  assert.throws(() => createServer({ signingSecret: "", fetchSource: async () => Buffer.alloc(0) }));
});

// ---------- allow-list ----------

async function assertRefused(source, { tunnel = false } = {}) {
  tunnelled = [];
  const res = await get(source);
  assert.equal(res.status, 403, source);
  assert.match(res.headers.get("cache-control"), /s-maxage=\d+/);
  if (!tunnel) assert.deepEqual(tunnelled, [], `${source} must not reach the network`);
}

for (const source of [
  "http://elsewhere.test/good.jpg", // host not listed
  "http://cdn.test/good.jpg", // "*." is subdomains only
  "http://evilcdn.test/good.jpg",
  "http://images.test.evil.test/good.jpg",
  "https://images.test/good.jpg", // other scheme
  "http://images.test:8080/good.jpg", // other port
  "http://images.test:8500/good.jpg", // that port only for /bucket/
  "http://images.test:8500/bucket-other/good.jpg",
  "http://images.test:8500/bucket/../good.jpg",
  "http://user:pass@images.test/good.jpg", // credentials
  "file:///etc/passwd",
  "data:image/png;base64,iVBORw0KGgo=",
  "ftp://images.test/good.jpg",
  "http://kubernetes.default.svc/",
  "http://10.43.0.1/",
  "http://[::1]/",
]) {
  test(`refuses a source off the allow-list: ${source}`, () => assertRefused(source));
}

test("allows a listed wildcard subdomain and a listed port + path", async () => {
  assert.equal((await get("http://a.cdn.test/good.jpg")).status, 200);
  assert.equal((await get("http://images.test:8500/bucket/good.jpg")).status, 200);
});

// ---------- private addresses ----------

test("logs each refusal at warn with the refused host", async () => {
  const lines = [];
  const warn = console.warn;
  console.warn = (line) => lines.push(line);
  try {
    await get("http://elsewhere.test/good.jpg");
    await get("http://images.test/to-elsewhere");
    await get("http://images.test/missing.jpg"); // the origin's own 4xx is no refusal
  } finally {
    console.warn = warn;
  }
  assert.equal(lines.length, 2);
  assert.match(lines[0], /^Source not allowed: host=elsewhere\.test /);
  assert.match(lines[1], /^Source not allowed: host=elsewhere\.test .*url=http:\/\/images\.test\/to-elsewhere$/);
});

for (const host of Object.keys(DNS)) {
  test(`refuses an allowed host that resolves to a private address: ${host}`,
    () => assertRefused(`http://${host}/good.jpg`));
}

test("refuses an allow-listed private IP literal", () => assertRefused("http://127.0.0.1/good.jpg"));

test("isBlockedAddress covers private, loopback, link-local, CGNAT, multicast, ULA, mapped", () => {
  for (const address of ["10.1.2.3", "172.16.0.1", "192.168.1.1", "127.0.0.1", "169.254.169.254", "100.64.0.1",
    "0.0.0.0", "224.0.0.1", "255.255.255.255", "::1", "::", "fd00::1", "fe80::1", "ff02::1", "::ffff:127.0.0.1",
    "64:ff9b::a00:1", "2002:a00:1::1"]) {
    assert.equal(isBlockedAddress(address), true, address);
  }
  for (const address of ["93.184.216.34", "1.1.1.1", "2a00:1450:4001:80b::200e"]) {
    assert.equal(isBlockedAddress(address), false, address);
  }
});

test("pinnedLookup hands out only checked addresses", async () => {
  const lookup = pinnedLookup(fakeResolve);
  const call = (host, options) => new Promise((resolve) => lookup(host, options, (...args) => resolve(args)));
  assert.deepEqual(await call("images.test", {}), [null, "93.184.216.34", 4]);
  assert.deepEqual(await call("images.test", { all: true }), [null, [{ address: "93.184.216.34", family: 4 }]]);
  const [err] = await call("private.cdn.test", {});
  assert.equal(err.status, 403);
});

test("without a proxy, connects only to checked addresses", async () => {
  const direct = await startImageProxy({ proxy: null });
  tunnelled = [];
  const res = await get("http://loopback.cdn.test/good.jpg", direct);
  assert.equal(res.status, 403);
});

// ---------- redirects ----------

test("follows a redirect to an allowed source", async () => {
  assert.equal((await get("http://images.test/to-good")).status, 200);
});

for (const path of ["/to-elsewhere", "/to-private", "/to-metadata-ip"]) {
  test(`refuses a redirect off the allow-list or to a private address: ${path}`, async () => {
    tunnelled = [];
    const res = await get(`http://images.test${path}`);
    assert.equal(res.status, 403);
    assert.deepEqual(tunnelled, ["images.test:80"]);
  });
}

test("stops after a few redirects", async () => {
  assert.equal((await get("http://images.test/loop")).status, 502);
});

// ---------- limits ----------

test("refuses a source that is not an image type", async () => {
  const res = await get("http://images.test/page.html");
  assert.equal(res.status, 415);
});

test("refuses a source over the size limit, declared or streamed", async () => {
  const small = await startImageProxy({ maxBytes: 150_000 });
  assert.equal((await get("http://images.test/big.jpg", small)).status, 413);
  assert.equal((await get("http://images.test/chunked-big.jpg", small)).status, 413);
});

test("times out a source that never answers", async () => {
  const quick = await startImageProxy({ timeoutMs: 300 });
  assert.equal((await get("http://images.test/hang.jpg", quick)).status, 504);
});

test("answers 403 when the egress proxy refuses", async () => {
  const listed = await startImageProxy({ allowlist: parseAllowlist("http://images.example/") });
  assert.equal((await get("http://images.example/good.jpg", listed)).status, 403);
});

test("parseAllowlist: empty refuses all, bad entries fail loudly", () => {
  assert.deepEqual(parseAllowlist(""), []);
  assert.deepEqual(parseAllowlist(undefined), []);
  assert.throws(() => parseAllowlist("images.test"));
  assert.throws(() => parseAllowlist("gopher://images.test/"));
  assert.deepEqual(parseAllowlist("https://S3.Example.com:8443/bucket"), [
    { protocol: "https:", host: "s3.example.com", wildcard: false, port: 8443, pathPrefix: "/bucket/" },
  ]);
});

// ---------- our bucket, by path ----------

async function imageMeta(res) {
  return sharp(Buffer.from(await res.arrayBuffer())).metadata();
}

test("serves an object of our bucket by its path, unsigned", async () => {
  const res = await fetch(`${proxyUrl}/good.jpg?w=100&f=webp`);
  assert.equal(res.status, 200);
  assert.match(res.headers.get("cache-control"), /immutable/);
  const meta = await imageMeta(res);
  assert.equal(meta.format, "webp");
  assert.equal(meta.width, 100);
});

test("the last of a repeated parameter wins", async () => {
  const res = await fetch(`${proxyUrl}/good.jpg?w=100&f=webp&f=jpeg&w=300`);
  const meta = await imageMeta(res);
  assert.equal(meta.format, "jpeg");
  assert.equal(meta.width, 300);
});

test("passes a missing object's 404 through, cacheable", async () => {
  const res = await fetch(`${proxyUrl}/missing.jpg?w=100`);
  assert.equal(res.status, 404);
  assert.match(res.headers.get("cache-control"), /s-maxage=\d+/);
});

test("dot segments, even escaped, resolve inside the bucket", async () => {
  for (const path of ["/%2e%2e/good.jpg", "/a/%2E%2E/%2e%2e/good.jpg", "/x/../../good.jpg"]) {
    assert.equal((await fetch(`${proxyUrl}${path}?w=50`)).status, 200, path);
  }
});

for (const path of [
  "/a%2F..%2Fgood.jpg", "/a%2f%2e%2e%2fgood.jpg", "/a//good.jpg", "/.env", "/a/.hidden",
  "/a%5C..%5Cgood.jpg", "/a%00.jpg", "/a%0A.jpg", "/bad%zz.jpg", `/${"a".repeat(600)}`,
]) {
  test(`answers 404 without a fetch for a path outside the bucket's keys: ${path.slice(0, 40)}`, async () => {
    tunnelled = [];
    const res = await fetch(`${proxyUrl}${path}`);
    assert.equal(res.status, 404, path);
    assert.deepEqual(tunnelled, [], `${path} must not reach the network`);
  });
}

test("answers 404 for every path when no bucket is set", async () => {
  const noBucket = await startImageProxy({}, { bucketBaseUrl: "" });
  tunnelled = [];
  assert.equal((await fetch(`${noBucket}/good.jpg`)).status, 404);
  assert.deepEqual(tunnelled, []);
});

test("refuses to start with a bucket URL that does not end with /", () => {
  assert.throws(() => createServer({
    signingSecret: SECRET, fetchSource: async () => Buffer.alloc(0), bucketBaseUrl: "http://images.test/bucket",
  }));
});

// ---------- media of our bucket, streamed ----------

test("streams a playlist of our bucket with the HLS type, cached for a year", async () => {
  const res = await fetch(`${proxyUrl}/fire/master.m3u8`);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("content-type"), "application/vnd.apple.mpegurl");
  assert.match(res.headers.get("cache-control"), /max-age=31536000, s-maxage=31536000, immutable/);
  assert.equal(await res.text(), files["/bucket/fire/master.m3u8"].toString());
});

test("streams a whole video as it is, past the image size limit", async () => {
  const small = await startImageProxy({ maxBytes: 1000 });
  const res = await fetch(`${small}/fire/clip.mp4`);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("content-type"), "video/mp4");
  assert.equal(res.headers.get("content-length"), "300000");
  assert.equal(res.headers.get("etag"), '"v1"');
  assert.deepEqual(Buffer.from(await res.arrayBuffer()), files["/bucket/fire/clip.mp4"]);
});

test("serves a byte range: 206 with its Content-Range", async () => {
  const res = await fetch(`${proxyUrl}/fire/clip.mp4`, { headers: { Range: "bytes=1000-1099" } });
  assert.equal(res.status, 206);
  assert.equal(res.headers.get("content-range"), "bytes 1000-1099/300000");
  assert.equal(res.headers.get("accept-ranges"), "bytes");
  assert.deepEqual(Buffer.from(await res.arrayBuffer()), files["/bucket/fire/clip.mp4"].subarray(1000, 1100));
});

test("answers a TV's daily conditional check with a 304", async () => {
  const res = await fetch(`${proxyUrl}/fire/clip.mp4`, { headers: { "If-None-Match": '"v1"' } });
  assert.equal(res.status, 304);
  assert.equal(res.headers.get("etag"), '"v1"');
});

test("HEAD answers a media file's size without its body", async () => {
  const res = await fetch(`${proxyUrl}/fire/clip.mp4`, { method: "HEAD" });
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("content-length"), "300000");
  assert.equal(originSaw["user-agent"], "radio-crestin-image-proxy");
});

test("a malformed Range header is not passed on: the whole file", async () => {
  const res = await fetch(`${proxyUrl}/fire/clip.mp4`, { headers: { Range: "bytes=0-1,5-9" } });
  assert.equal(res.status, 200);
  assert.equal(originSaw.range, undefined);
  await res.arrayBuffer();
});

test("a range past the end is a 416 nobody keeps", async () => {
  const res = await fetch(`${proxyUrl}/fire/clip.mp4`, { headers: { Range: "bytes=900000-" } });
  assert.equal(res.status, 416);
  assert.equal(res.headers.get("cache-control"), "no-store");
});

test("a missing media file is a 404 the CDN may keep a while", async () => {
  const res = await fetch(`${proxyUrl}/fire/missing.mp4`);
  assert.equal(res.status, 404);
  assert.match(res.headers.get("cache-control"), /s-maxage=3600/);
});

test("HEAD on an image path is refused", async () => {
  assert.equal((await fetch(`${proxyUrl}/good.jpg`, { method: "HEAD" })).status, 405);
});

test("a media path outside the bucket's keys is 404 without a fetch", async () => {
  tunnelled = [];
  for (const path of ["/.hidden.mp4", "/a%2F..%2Fclip.mp4", "/a//clip.m3u8"]) {
    assert.equal((await fetch(`${proxyUrl}${path}`)).status, 404, path);
  }
  assert.deepEqual(tunnelled, []);
});
