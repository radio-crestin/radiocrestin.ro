import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { sitemapEntries } from "../../../scripts/generate-sitemap.cjs";

const SITE = "https://www.radiocrestin.ro";
let dist: string;

const page = (url: string, { robots = "index, follow", canonical = url as string | null } = {}) => {
  mkdirSync(path.join(dist, url), { recursive: true });
  writeFileSync(
    path.join(dist, url, "index.html"),
    `<head><meta name="robots" content="${robots}">` +
      `${canonical === null ? "" : `<link rel="canonical" href="${SITE}${canonical}">`}</head>`,
  );
};

const locs = () => sitemapEntries(dist).map((entry: { loc: string }) => entry.loc);

beforeEach(() => {
  dist = mkdtempSync(path.join(tmpdir(), "sitemap-"));
});
afterEach(() => rmSync(dist, { recursive: true, force: true }));

describe("sitemapEntries", () => {
  it("lists the built pages that are indexed under their own URL", () => {
    page("/");
    page("/radio-gosen/");
    page("/contact/mesaj/");
    page("/radio-gosen/reviews/", { robots: "noindex, follow", canonical: null });
    page("/radio-gosen/recent-songs/", { canonical: "/radio-gosen/" });
    writeFileSync(path.join(dist, "404.html"), "");

    expect(locs()).toEqual([`${SITE}/`, `${SITE}/contact/mesaj/`, `${SITE}/radio-gosen/`]);
  });

  it("leaves out the old versions of the terms", () => {
    page("/termeni-statii/");
    page("/termeni-statii/2026-12-09/");

    expect(locs()).toEqual([`${SITE}/termeni-statii/`]);
  });

  it("gives stations, known pages and new pages their priority and change frequency", () => {
    page("/radio-gosen/");
    page("/radio-gosen/reviews/", { robots: "noindex, follow", canonical: null });
    page("/predici/");
    page("/pagina-noua/");

    expect(sitemapEntries(dist)).toEqual([
      { loc: `${SITE}/pagina-noua/`, priority: "0.5", changefreq: "monthly" },
      { loc: `${SITE}/predici/`, priority: "0.8", changefreq: "weekly" },
      { loc: `${SITE}/radio-gosen/`, priority: "0.9", changefreq: "daily" },
    ]);
  });
});
