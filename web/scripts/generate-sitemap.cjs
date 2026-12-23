/**
 * Writes dist/client/sitemap.xml from the pages the build wrote, so it lists exactly the pages that exist: a new page
 * gets in by itself, and a station the site doesn't show (no "web" in its `platforms`) never does. Listed is every
 * page that search engines may index under its own URL: not the noindexed ones (/<slug>/reviews/), not those whose
 * canonical is another page (/<slug>/recent-songs/), and not the old versions of the terms (/termeni-statii/<date>/).
 *
 * Only <loc>: Google ignores <priority> and <changefreq>, and stops trusting a <lastmod> that is the day of the build.
 * Run after `astro build`.
 */
const fs = require("node:fs");
const path = require("node:path");

const SITE_URL = "https://www.radiocrestin.ro";
const DIST = path.join(__dirname, "..", "dist", "client");
const OLD_VERSION = /\/\d{4}-\d{2}-\d{2}\/$/;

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

const sitemapUrls = (dist) =>
  pagePaths(dist).filter((page) => isListed(dist, page)).sort().map((page) => `${SITE_URL}${page}`);

function generateSitemap() {
  const urls = sitemapUrls(DIST);
  // The pages' <head> changed and nothing matches anymore: better no deploy than an empty sitemap.
  if (!urls.includes(`${SITE_URL}/`)) throw new Error("The home page is missing from the sitemap");
  const sitemap = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.map((url) => `  <url><loc>${url}</loc></url>`).join("\n")}
</urlset>
`;
  fs.writeFileSync(path.join(DIST, "sitemap.xml"), sitemap);
  console.log(`[sitemap] wrote ${urls.length} URLs to dist/client/sitemap.xml`);
}

if (require.main === module) generateSitemap();

module.exports = { sitemapUrls };
