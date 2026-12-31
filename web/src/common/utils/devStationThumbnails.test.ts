import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { stationThumbnailsInDev } from "../../../scripts/dev-station-thumbnails.mjs";

// `astro dev` without `npm run download-thumbnails`: a missing logo must never reach Astro, whose 404 page breaks the
// open page there.
const folder = new URL("../../../public/station-thumbnails/", import.meta.url);
const made = new URL("dev-test-logo.webp", folder);

const ask = (path: string) => {
  let handler: any;
  stationThumbnailsInDev().configureServer({ middlewares: { use: (_route: string, fn: any) => (handler = fn) } });
  const res = { writeHead: vi.fn(), end: vi.fn() };
  const next = vi.fn();
  // connect takes the route off `url`, up to its last slash
  handler({ url: path, originalUrl: `/station-thumbnails${path}` }, res, next);
  return { res, next };
};

describe("a station's logo in `astro dev`", () => {
  beforeAll(() => {
    mkdirSync(folder, { recursive: true });
    writeFileSync(made, "");
  });
  afterAll(() => rmSync(made));

  it("comes from the live site when it isn't downloaded", () => {
    const { res, next } = ask("/no-such-station.sm.webp?v=1");
    expect(res.writeHead).toHaveBeenCalledWith(302, {
      Location: "https://www.radiocrestin.ro/station-thumbnails/no-such-station.sm.webp?v=1",
    });
    expect(res.end).toHaveBeenCalled();
    expect(next).not.toHaveBeenCalled();
  });

  it("is the downloaded file when there is one", () => {
    const { res, next } = ask("/dev-test-logo.webp?v=1");
    expect(next).toHaveBeenCalled();
    expect(res.writeHead).not.toHaveBeenCalled();
  });
});
