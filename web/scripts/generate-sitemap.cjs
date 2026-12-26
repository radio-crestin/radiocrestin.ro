/**
 * Writes dist/client/sitemap.xml from the pages the build wrote, so it lists exactly the pages that exist: a new page
 * gets in by itself, and a station the site doesn't show (no "web" in its `platforms`) never does. Listed is every
 * page that search engines may index under its own URL: not the noindexed ones (/<slug>/reviews/), not those whose
 * canonical is another page (/<slug>/recent-songs/), and not the old versions of the terms (/termeni-statii/<date>/).
 *
 * <lastmod> is the day of the build. Run after `astro build`.
 */
const fs = require("node:fs");
const path = require("node:path");

const SITE_URL = "https://www.radiocrestin.ro";
const DIST = path.join(__dirname, "..", "dist", "client");
const OLD_VERSION = /\/\d{4}-\d{2}-\d{2}\/$/;

// <priority> and <changefreq>. A page that is in neither list still gets in, with DEFAULT_HINTS.
const STATION_HINTS = { priority: "0.9", changefreq: "daily" };
const DEFAULT_HINTS = { priority: "0.5", changefreq: "monthly" };
const PAGE_HINTS = {
  "/": { priority: "1.0", changefreq: "daily" },
  "/muzica-crestina/": { priority: "0.8", changefreq: "weekly" },
  "/predici/": { priority: "0.8", changefreq: "weekly" },
  "/radio-crestin-pentru-copii/": { priority: "0.8", changefreq: "weekly" },
  "/intrebari-frecvente/": { priority: "0.8", changefreq: "monthly" },
  "/descarca-aplicatia-radio-crestin/": { priority: "0.8", changefreq: "monthly" },
  "/church-hub/": { priority: "0.7", changefreq: "monthly" },
  "/privacy-policy/": { priority: "0.3", changefreq: "yearly" },
  "/terms-of-service/": { priority: "0.3", changefreq: "yearly" },
  "/termeni-statii/": { priority: "0.3", changefreq: "yearly" },
  "/termeni-producatori/": { priority: "0.3", changefreq: "yearly" },
  "/statistici/": { priority: "0.5", changefreq: "daily" },
  "/contact/": { priority: "0.5", changefreq: "yearly" },
  "/contact/mesaj/": { priority: "0.4", changefreq: "yearly" },
  "/contact/sugestie/": { priority: "0.4", changefreq: "yearly" },
  "/contact/problema/": { priority: "0.4", changefreq: "yearly" },
  "/contact/radio-nou/": { priority: "0.5", changefreq: "yearly" },
  "/contact/anunt/": { priority: "0.5", changefreq: "yearly" },
};

/** The URL paths ("/", "/radio-gosen/") of the pages in the build. */
function pagePaths(dist) {
  return fs.readdirSync(dist, { recursive: true })
    .map((file) => `/${file.split(path.sep).join("/")}`)
    .filter((file) => file.endsWith("/index.html"))
    .map((file) => file.slice(0, -"index.html".length));
}

function isListed(dist, page) {
  if (OLD_VERSION.test(page)) return false;
  const html = fs.readFileSync(path.join(dist, page, "index.html"), "utf8");
  const robots = html.match(/<meta name="robots" content="([^"]*)"/)?.[1] ?? "";
  const canonical = html.match(/<link rel="canonical" href="([^"]*)"/)?.[1];
  return !robots.includes("noindex") && canonical === `${SITE_URL}${page}`;
}

/** A station's page is the one with a reviews page under it. */
const isStation = (dist, page) => fs.existsSync(path.join(dist, page, "reviews", "index.html"));

const sitemapEntries = (dist) =>
  pagePaths(dist).filter((page) => isListed(dist, page)).sort().map((page) => ({
    loc: `${SITE_URL}${page}`,
    ...(PAGE_HINTS[page] ?? (isStation(dist, page) ? STATION_HINTS : DEFAULT_HINTS)),
  }));

function generateSitemap() {
  const entries = sitemapEntries(DIST);
  // The pages' <head> changed and nothing matches anymore: better no deploy than an empty sitemap.
  if (!entries.some(({ loc }) => loc === `${SITE_URL}/`)) throw new Error("The home page is missing from the sitemap");
  const today = new Date().toISOString().split("T")[0];
  const urls = entries.map(({ loc, priority, changefreq }) => `  <url>
    <loc>${loc}</loc>
    <lastmod>${today}</lastmod>
    <changefreq>${changefreq}</changefreq>
    <priority>${priority}</priority>
  </url>`);
  const sitemap = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.join("\n")}
</urlset>
`;
  fs.writeFileSync(path.join(DIST, "sitemap.xml"), sitemap);
  console.log(`[sitemap] wrote ${entries.length} URLs to dist/client/sitemap.xml`);
}

if (require.main === module) generateSitemap();

module.exports = { sitemapEntries };
