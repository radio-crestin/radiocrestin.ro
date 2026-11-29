/**
 * Writes dist/.well-known/apple-app-site-association: the file iOS fetches to let
 * the Radio Crestin app open www.radiocrestin.ro links (universal links), as
 * public/.well-known/assetlinks.json does for Android.
 *
 * It claims only the paths the app opens on its own:
 *   - /poveste/<slug>/  a story (the app's storySlugFromUri; /poveste/ alone is not one)
 *   - /<station>/...    a station page and its subpages (the app's stationSlugFromUri)
 * Every other page (FAQ, contact, statistici, ...) stays in Safari.
 *
 * The station list is read from the built pages (each station page has a
 * recent-songs subpage, no other page does), so it always matches what was built.
 * Served as application/json by public/_headers. Run after `astro build`.
 */
const fs = require("node:fs");
const path = require("node:path");

const DIST = path.join(__dirname, "..", "dist");

// Apple Team ID + bundle ID of the Runner target (mobile/ios/Runner.xcodeproj).
const APP_ID = "2KNY2RZVGC.com.radiocrestinsoftware.radioApp";
const STORY_PREFIX = "/poveste/";

function stationSlugs(dist) {
  return fs.readdirSync(dist, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && !entry.name.startsWith("_") && !entry.name.startsWith("."))
    .map((entry) => entry.name)
    .filter((name) => fs.existsSync(path.join(dist, name, "recent-songs", "index.html")))
    .sort();
}

function buildAssociation(slugs) {
  // iOS 13+ reads appIDs + components ("?*": at least one character, so the
  // /poveste/ index itself is left out); older iOS reads appID + paths.
  const components = [
    { "/": `${STORY_PREFIX}?*`, comment: "A story" },
    ...slugs.flatMap((slug) => [
      { "/": `/${slug}` },
      { "/": `/${slug}/*` },
    ]),
  ];
  const paths = [`${STORY_PREFIX}?*`, ...slugs.flatMap((slug) => [`/${slug}`, `/${slug}/*`])];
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
  fs.writeFileSync(out, JSON.stringify(buildAssociation(slugs)) + "\n");
  console.log(`[apple-app-site-association] wrote ${slugs.length} stations + stories to ${path.relative(process.cwd(), out)}`);
}

module.exports = { APP_ID, buildAssociation, stationSlugs };
