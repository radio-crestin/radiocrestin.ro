// Dev-only (astro.config.mjs): in `astro dev`, a station's logo that `npm run download-thumbnails` hasn't made comes
// from the live site. Left to Astro, the 404 page renders in the Worker's runner, which can't run esbuild
// (announcementsPrepaintScript), and its error covers the open page.
import { existsSync } from "node:fs";

const FOLDER = new URL("../public/station-thumbnails/", import.meta.url);

export const stationThumbnailsInDev = () => ({
  name: "station-thumbnails-in-dev",
  configureServer(server) {
    server.middlewares.use("/station-thumbnails/", (req, res, next) => {
      const file = decodeURIComponent(req.url.split("?")[0]);
      if (existsSync(new URL(`.${file}`, FOLDER))) return next();
      res.writeHead(302, { Location: `https://www.radiocrestin.ro${req.originalUrl}` });
      res.end();
    });
  },
});
