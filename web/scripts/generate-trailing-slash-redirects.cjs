/**
 * Writes dist/client/_redirects: a permanent (308) redirect from every page's slashless
 * URL to its canonical trailing-slash URL (/radio-gosen -> /radio-gosen/).
 *
 * The Worker's `html_handling: "auto-trailing-slash"` does the same redirect,
 * but as a temporary 307; search engines treat only 301/308 as a move. Cloudflare
 * applies _redirects before serving assets, so these rules win.
 * It also adds the few dynamic rules in DYNAMIC_RULES (placeholders).
 * Run after `astro build` (its assets are in dist/client/; the Worker in dist/server/).
 */
const fs = require("node:fs");
const path = require("node:path");

const DIST = path.join(__dirname, "..", "dist", "client");
const MAX_STATIC_RULES = 2000; // Cloudflare's limit for static _redirects rules

// The secret update links, which the Worker redirects to the partner portal: the request email's
// /<slug>/actualizare-date/<code>/ (its shown address, /<slug>/actualizare-date, too), and the old
// /actualizare-radio/<slug>/<code>/ (a station) and /actualizare-producator/<slug>/<code>/ (a music producer):
// their slashless URLs get the same 308 as every page's. The Worker answers them itself (`run_worker_first`) and
// leaves an unknown route, such as a slashless one, to these rules.
const DYNAMIC_RULES = [
  ...["actualizare-radio", "actualizare-producator"].flatMap((page) => [
    `/${page} /${page}/ 308`,
    `/${page}/:slug/:code /${page}/:slug/:code/ 308`,
  ]),
  "/:slug/actualizare-date /:slug/actualizare-date/ 308",
  "/:slug/actualizare-date/:code /:slug/actualizare-date/:code/ 308",
];

function pageDirectories(dir, prefix = "") {
  return fs.readdirSync(dir, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && !entry.name.startsWith("_"))
    .flatMap((entry) => {
      const url = `${prefix}/${entry.name}`;
      const full = path.join(dir, entry.name);
      const own = fs.existsSync(path.join(full, "index.html")) ? [url] : [];
      return [...own, ...pageDirectories(full, url)];
    });
}

const pages = pageDirectories(DIST);
if (pages.length > MAX_STATIC_RULES) {
  throw new Error(`${pages.length} pages exceed ${MAX_STATIC_RULES} static _redirects rules`);
}
const rules = [...pages.map((url) => `${encodeURI(url)} ${encodeURI(url)}/ 308`), ...DYNAMIC_RULES];
fs.writeFileSync(path.join(DIST, "_redirects"), rules.join("\n") + "\n");
console.log(`[trailing-slash-redirects] wrote ${rules.length} rules to dist/client/_redirects`);
