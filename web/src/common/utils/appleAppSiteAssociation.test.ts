import { createRequire } from "node:module";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";

const require = createRequire(import.meta.url);
const { APP_ID, buildAssociation, publicComponents, stationSlugs } = require("../../../scripts/generate-apple-app-site-association.cjs");

const dirs: string[] = [];
function fakeDist(pages: string[]): string {
  const dist = fs.mkdtempSync(path.join(os.tmpdir(), "aasa-"));
  dirs.push(dist);
  for (const page of pages) {
    fs.mkdirSync(path.join(dist, page), { recursive: true });
    fs.writeFileSync(path.join(dist, page, "index.html"), "");
  }
  return dist;
}
afterEach(() => dirs.splice(0).forEach((d) => fs.rmSync(d, { recursive: true, force: true })));

describe("apple-app-site-association", () => {
  it("takes the stations from the built pages, not the site's own pages", () => {
    const dist = fakeDist([
      "radio-gosen", "radio-gosen/recent-songs", "radio-gosen/reviews",
      "aripi-spre-cer", "aripi-spre-cer/recent-songs",
      "intrebari-frecvente", "contact", "contact/mesaj", "story", "story/cantec-nou",
      "_astro",
    ]);
    expect(stationSlugs(dist)).toEqual(["aripi-spre-cer", "radio-gosen"]);
  });

  it("claims stories and stations for the app, in both formats Apple reads", () => {
    const { applinks } = buildAssociation(["radio-gosen"]);
    expect(applinks.apps).toEqual([]);
    expect(applinks.details).toHaveLength(1);
    const [detail] = applinks.details;
    expect(APP_ID).toBe("2KNY2RZVGC.com.radiocrestinsoftware.radioApp");
    expect(detail.appIDs).toEqual([APP_ID]);
    expect(detail.appID).toBe(APP_ID);
    expect(detail.components.map((c: { "/": string }) => c["/"])).toEqual(["/story/?*", "/radio-gosen", "/radio-gosen/"]);
    expect(detail.paths).toEqual(["/story/?*", "/radio-gosen", "/radio-gosen/"]);
  });

  it("keeps the hand-written file's components (the playlist item link) before the stories and stations", () => {
    const kept = publicComponents();
    expect(kept).toContainEqual(expect.objectContaining({ "/": "/*", "?": { item: "*" } }));
    const [detail] = buildAssociation(["radio-gosen"], kept).applinks.details;
    expect(detail.components.slice(0, kept.length)).toEqual(kept);
    expect(detail.components.slice(kept.length).map((c: { "/": string }) => c["/"])).toEqual(["/story/?*", "/radio-gosen", "/radio-gosen/"]);
  });

  it("leaves a station's subpages (the mailed update link, a shared song, a new review) to the browser: the app has no such pages", () => {
    // As iOS reads it: the first component that matches decides; `exclude` keeps the link in the browser.
    const matches = (pattern: string, value: string) =>
      new RegExp(`^${pattern.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\?/g, ".").replace(/\*/g, ".*")}$`).test(value);
    const [detail] = buildAssociation(["radio-gosen"], publicComponents()).applinks.details;
    const opensApp = (link: string) => {
      const url = new URL(link, "https://www.radiocrestin.ro");
      const first = detail.components.find((c: { "/"?: string; "?"?: Record<string, string>; exclude?: boolean }) =>
        matches(c["/"] ?? "*", url.pathname) &&
        Object.entries(c["?"] ?? {}).every(([name, value]) => url.searchParams.has(name) && matches(value, url.searchParams.get(name)!)));
      return !!first && !first.exclude;
    };
    for (const link of ["/radio-gosen", "/radio-gosen/", "/story/colinde/", "/radio-gosen/?item=12"])
      expect(opensApp(link), link).toBe(true);
    expect(opensApp("/contact/")).toBe(false);
    for (const page of ["actualizare-date", "actualizare-date/", "actualizare-date/cod123/", "melodie/12/", "adauga-recenzie/"]) {
      const link = `/radio-gosen/${page}`;
      expect(opensApp(link), link).toBe(false);
    }
  });
});
