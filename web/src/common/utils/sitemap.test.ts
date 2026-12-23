import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { sitemapUrls } from "../../../scripts/generate-sitemap.cjs";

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

beforeEach(() => {
  dist = mkdtempSync(path.join(tmpdir(), "sitemap-"));
});
afterEach(() => rmSync(dist, { recursive: true, force: true }));

describe("sitemapUrls", () => {
  it("lists the built pages that are indexed under their own URL", () => {
    page("/");
    page("/radio-gosen/");
    page("/contact/mesaj/");
    page("/radio-gosen/reviews/", { robots: "noindex, follow", canonical: null });
    page("/radio-gosen/recent-songs/", { canonical: "/radio-gosen/" });
    writeFileSync(path.join(dist, "404.html"), "");

    expect(sitemapUrls(dist)).toEqual([`${SITE}/`, `${SITE}/contact/mesaj/`, `${SITE}/radio-gosen/`]);
  });

  it("leaves out the old versions of the terms", () => {
    page("/termeni-statii/");
    page("/termeni-statii/2026-12-09/");

    expect(sitemapUrls(dist)).toEqual([`${SITE}/termeni-statii/`]);
  });
});
