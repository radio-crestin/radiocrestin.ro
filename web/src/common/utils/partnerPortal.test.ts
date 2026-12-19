import { describe, expect, it } from "vitest";
import { codeFromLocation, portalRedirect, portalUrl } from "./partnerPortal";

const PORTAL = "https://admin.radiocrestin.ro/portal";

describe("codeFromLocation", () => {
  it("reads the code after the slug, for a station and a producer", () => {
    expect(codeFromLocation("/actualizare-radio/radio-exemplu/4stds8bfef/", "")).toBe("4stds8bfef");
    expect(codeFromLocation("/actualizare-radio/radio-exemplu/4stds8bfef", "")).toBe("4stds8bfef");
    expect(codeFromLocation("/actualizare-producator/grupul-exemplu/4stds8bfef/", "")).toBe("4stds8bfef");
  });

  it("reads the code after a station's actualizare-date, the request email's link", () => {
    expect(codeFromLocation("/aripi-spre-cer/actualizare-date/4stds8bfef/", "")).toBe("4stds8bfef");
    expect(codeFromLocation("/aripi-spre-cer/actualizare-date/", "")).toBeNull();
    expect(codeFromLocation("/aripi-spre-cer/actualizare-date/x/4stds8bfef/", "")).toBeNull();
  });

  it("falls back to ?cod= and refuses anything else", () => {
    expect(codeFromLocation("/actualizare-radio/", "?cod=4stds8bfef")).toBe("4stds8bfef");
    expect(codeFromLocation("/actualizare-radio/", "")).toBeNull();
    expect(codeFromLocation("/actualizare-radio/x/NOT_A-CODE/", "")).toBeNull();
    expect(codeFromLocation("/acord-statie/4stds8bfef/", "")).toBeNull();
  });
});

describe("portalUrl", () => {
  it("sends an old link to the admin's access page for its code", () => {
    expect(portalUrl(new URL("https://www.radiocrestin.ro/actualizare-radio/radio-exemplu/4stds8bfef/"))).toBe(
      `${PORTAL}/acces/4stds8bfef/`,
    );
    expect(portalUrl(new URL("https://www.radiocrestin.ro/actualizare-producator/?cod=4stds8bfef"))).toBe(
      `${PORTAL}/acces/4stds8bfef/`,
    );
  });

  it("sends the request email's link to the access page, and its shown address to the sign-in", () => {
    expect(portalUrl(new URL("https://www.radiocrestin.ro/aripi-spre-cer/actualizare-date/4stds8bfef/"))).toBe(
      `${PORTAL}/acces/4stds8bfef/`,
    );
    expect(portalUrl(new URL("https://www.radiocrestin.ro/aripi-spre-cer/actualizare-date/"))).toBe(`${PORTAL}/`);
  });

  it("sends a link without a valid code to the admin's sign-in", () => {
    expect(portalUrl(new URL("https://www.radiocrestin.ro/actualizare-radio/"))).toBe(`${PORTAL}/`);
    expect(portalUrl(new URL("https://www.radiocrestin.ro/actualizare-radio/x/<script>/"))).toBe(`${PORTAL}/`);
  });
});

describe("portalRedirect", () => {
  it("is a temporary redirect that is never cached, indexed or passed on as a referrer", () => {
    const response = portalRedirect(new URL("https://www.radiocrestin.ro/actualizare-radio/radio-exemplu/4stds8bfef/"));
    expect(response.status).toBe(302);
    expect(response.headers.get("Location")).toBe(`${PORTAL}/acces/4stds8bfef/`);
    expect(response.headers.get("Cache-Control")).toBe("private, no-store");
    expect(response.headers.get("X-Robots-Tag")).toBe("noindex, nofollow");
    expect(response.headers.get("Referrer-Policy")).toBe("no-referrer");
  });
});
