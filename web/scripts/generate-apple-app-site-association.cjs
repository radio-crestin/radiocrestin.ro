/**
 * Writes dist/client/.well-known/apple-app-site-association: the file iOS fetches to
 * let the Radio Crestin app open www.radiocrestin.ro links (universal links), as
 * public/.well-known/assetlinks.json does for Android.
 *
 * It keeps the components of public/.well-known/apple-app-site-association (a
 * playlist item's ?item= link, the Apple TV's QR code), then claims the paths the
 * app opens on its own:
 *   - /story/<slug>/  a story (the app's storySlugFromUri; /story/ alone is not one)
 *   - /<station>/  a station's own page (the app's stationSlugFromUri)
 * Every other page stays in Safari: FAQ, contact, ... and a station's subpages (a shared song,
 * the mailed update form, a new review), as the app only plays the station for those.
 *
 * The station list is read from the built pages (each station page has a
 * recent-songs subpage, no other page does), so it always matches what was built.
 * Served as application/json by public/_headers. Run after `astro build` (its assets
 * are in dist/client/; the Worker in dist/server/).
 */
const fs = require("node:fs");
const path = require("node:path");

const DIST = path.join(__dirname, "..", "dist", "client");
const PUBLIC_FILE = path.join(__dirname, "..", "public", ".well-known", "apple-app-site-association");

// Apple Team ID + bundle ID of the Runner target (mobile/ios/Runner.xcodeproj).
const APP_ID = "2KNY2RZVGC.com.radiocrestinsoftware.radioApp";
const STORY_PREFIX = "/story/";

function stationSlugs(dist) {
  return fs.readdirSync(dist, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && !entry.name.startsWith("_") && !entry.name.startsWith("."))
    .map((entry) => entry.name)
    .filter((name) => fs.existsSync(path.join(dist, name, "recent-songs", "index.html")))
    .sort();
}

// The hand-written file's components (public/.well-known/), which the built one keeps first.
function publicComponents(file = PUBLIC_FILE) {
  if (!fs.existsSync(file)) return [];
  const details = JSON.parse(fs.readFileSync(file, "utf8")).applinks?.details ?? [];
  return details.filter((detail) => (detail.appIDs ?? []).includes(APP_ID)).flatMap((detail) => detail.components ?? []);
}

function buildAssociation(slugs, extraComponents = []) {
  // iOS 13+ reads appIDs + components ("?*": at least one character, so the
  // /story/ index itself is left out); older iOS reads appID + paths.
  const components = [
    ...extraComponents,
    { "/": `${STORY_PREFIX}?*`, comment: "A story" },
    ...slugs.flatMap((slug) => [
      { "/": `/${slug}` },
      { "/": `/${slug}/` },
    ]),
  ];
  const paths = [`${STORY_PREFIX}?*`, ...slugs.flatMap((slug) => [`/${slug}`, `/${slug}/`])];
  return {
    applinks: {
      apps: [],
      details: [{ appIDs: [APP_ID], components, appID: APP_ID, paths }],
    },
  };
}

if (require.main === module) {
  const slugs = stationSlugs(DIST);
  if (slugs.length === 0) {
    throw new Error("No station pages in dist/: run after `astro build`");
  }
  const out = path.join(DIST, ".well-known", "apple-app-site-association");
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.writeFileSync(out, JSON.stringify(buildAssociation(slugs, publicComponents())) + "\n");
  console.log(`[apple-app-site-association] wrote ${slugs.length} stations + stories to ${path.relative(process.cwd(), out)}`);
}

module.exports = { APP_ID, buildAssociation, publicComponents, stationSlugs };
