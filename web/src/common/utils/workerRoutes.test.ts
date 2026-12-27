import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { parseSongPath, songPath } from "./songShare";

// wrangler.jsonc sends only these paths to the Worker; every other one is a file or the 404 page. A merge once
// dropped the song links from it, and every song shared from the apps opened the 404 page.
const root = path.resolve(__dirname, "../../..");
const config = JSON.parse(readFileSync(path.join(root, "wrangler.jsonc"), "utf8").replace(/^\s*\/\/.*$/gm, ""));
const reachesWorker = (pathname: string) =>
  (config.assets.run_worker_first as string[]).some((pattern) =>
    new RegExp(`^${pattern.split("*").map((part) => part.replace(/[.?+^${}()|[\]\\]/g, "\\$&")).join(".*")}$`).test(pathname),
  );

describe("the paths the Worker answers", () => {
  it("are sent to our Worker, which knows the song links", () => {
    expect(config.main).toBe("./worker/index.ts");
  });

  it("include a shared song's link, with and without its last slash", () => {
    const link = songPath({ stationSlug: "alt-fm", songId: 123 });
    expect(parseSongPath(link)).not.toBeNull();
    expect(reachesWorker(link)).toBe(true);
    expect(reachesWorker(link.replace(/\/$/, ""))).toBe(true);
  });

  it("include the update links, and no ordinary page", () => {
    expect(reachesWorker("/alt-fm/actualizare-date/cod/")).toBe(true);
    expect(reachesWorker("/actualizare-radio/alt-fm/cod/")).toBe(true);
    for (const page of ["/", "/alt-fm/", "/alt-fm/recent-songs/", "/contact/", "/_astro/a.js"]) {
      expect(reachesWorker(page)).toBe(false);
    }
  });
});
