import { defineConfig } from "astro/config";
import react from "@astrojs/react";
import cloudflare from "@astrojs/cloudflare";
import { stationThumbnailsInDev } from "./scripts/dev-station-thumbnails.mjs";

export default defineConfig({
  site: "https://www.radiocrestin.ro",
  // The host serves directory-format pages and 308-redirects /x to /x/;
  // canonicals and the sitemap use the trailing-slash form to match.
  trailingSlash: "always",
  // Every page is prerendered and served as a static asset, as before; only the pages that set
  // `export const prerender = false` (the update links, /<slug>/actualizare-date/<code>/ and the old
  // /actualizare-radio/<slug>/<code>/ and /actualizare-producator/…, redirected to the partner portal) run on the
  // Worker (wrangler.jsonc `run_worker_first`).
  output: "static",
  adapter: cloudflare({
    // Prerendering runs on Node, as it did without the adapter: build-time code uses Node APIs.
    prerenderEnvironment: "node",
    // Images are optimized at build with Sharp, as before; the Worker serves none.
    imageService: "compile",
  }),
  // No sessions, so no KV namespace for them.
  session: false,
  // Astro 7 changed the default to 'jsx', which strips the space between
  // adjacent inline elements (<span>a</span> <em>b</em> → "ab") and reshuffles
  // the HTML byte layout enough to move the parser's mid-hero paint yield
  // (intermittent ~0.013 CLS on station pages in the throttled probe).
  // `true` keeps the v6 HTML-aware compression the site was tuned against.
  compressHTML: true,
  // Page CSS goes inline in the HTML: as separate files the three per-page
  // stylesheets are render-blocking round-trips (~0.5-0.85s of blank screen
  // on 4G), while the HTML they'd ride in is served max-age=0 regardless.
  build: {
    inlineStylesheets: "always",
  },
  prefetch: false,
  integrations: [react()],
  image: {
    domains: ["fsn1.your-objectstorage.com"],
  },
  vite: {
    // Dev-only: a busy port is an error, not a silent move to the next one, where another server is expected.
    server: { strictPort: true },
    build: {
      // ios15 keeps Lightning CSS from stripping -webkit-text-size-adjust
      cssTarget: ["chrome100", "edge100", "firefox115", "safari15", "ios15"],
    },
    plugins: [
      {
        // Dev-only: Vite serves public/*.txt as text/plain without charset,
        // so browsers decode UTF-8 diacritics as Windows-1252. Production
        // (Cloudflare) already sends charset=utf-8.
        name: "txt-charset-utf8",
        configureServer(server) {
          server.middlewares.use((req, res, next) => {
            if (req.url?.split("?")[0].endsWith(".txt")) {
              res.setHeader("Content-Type", "text/plain; charset=utf-8");
            }
            next();
          });
        },
      },
      stationThumbnailsInDev(),
    ],
    environments: {
      client: {
        build: {
          sourcemap: "hidden",
        },
      },
      ssr: {
        optimizeDeps: {
          // Dev only: the Worker's runner has no `require`, and the adapter pre-bundles Astro's own copy of
          // picomatch (CommonJS) but not the one internal-helpers loads, which stopped `astro dev` at start.
          include: ["@astrojs/cloudflare > @astrojs/internal-helpers > picomatch"],
        },
      },
    },
    resolve: {
      alias: {
        "@/": new URL("./src/common/", import.meta.url).pathname,
      },
    },
    optimizeDeps: {
      // hls.js is only reached via dynamic import(), so Vite's startup scan
      // misses it; without pre-bundling it gets discovered mid-session and
      // stale tabs hit "504 Outdated Optimize Dep" on the player.
      include: ["react-dom/client", "hls.js"],
    },
    css: {
      preprocessorOptions: {
        scss: {
          api: "modern-compiler",
          loadPaths: ["."],
        },
      },
    },
  },
});
