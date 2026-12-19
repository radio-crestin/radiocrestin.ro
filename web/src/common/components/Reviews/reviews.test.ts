// A review's optional email (the form) and the station's reply (the lists), as the reviews
// API contract has them. Layout and both themes are checked in the browser.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { REVIEW_COPY } from "./copy";
import { reviewEmailError } from "./reviewEmail";
import EmailField from "./ReviewModal/EmailField";
import StationReply from "./StationReply";

describe("the reviewer's optional email", () => {
  it("may be left empty", () => {
    expect(reviewEmailError("")).toBeUndefined();
    expect(reviewEmailError("   ")).toBeUndefined();
  });

  it("takes an address, spaces around it trimmed", () => {
    expect(reviewEmailError("ana@exemplu.ro")).toBeUndefined();
    expect(reviewEmailError("  ana.pop+radio@mail.exemplu.ro ")).toBeUndefined();
  });

  it("refuses what is not an address, in the contract's words", () => {
    for (const value of ["ana", "ana@", "@exemplu.ro", "ana@exemplu", "ana pop@exemplu.ro", "ana@@exemplu.ro"]) {
      expect(reviewEmailError(value)).toBe(REVIEW_COPY.emailInvalid);
    }
  });

  it("refuses an address longer than the API keeps (254)", () => {
    const local = "a".repeat(64);
    const fits = `${local}@${"b".repeat(254 - 64 - 1 - 3)}.ro`;
    expect(fits).toHaveLength(254);
    expect(reviewEmailError(fits)).toBeUndefined();
    expect(reviewEmailError(`a${fits}`)).toBe(REVIEW_COPY.emailInvalid);
  });
});

describe("the email field", () => {
  const render = (error?: string) =>
    renderToStaticMarkup(createElement(EmailField, { value: "", error, onChange: () => {} }));

  it("says it is optional and what the address is for", () => {
    const html = render();
    expect(html).toContain(">E-mail (opțional)</label>");
    expect(html).toContain("Îți scriem doar dacă postul îți răspunde. Nu publicăm adresa ta.");
    expect(html).toMatch(/<input[^>]*type="email"[^>]*autoComplete="email"|<input[^>]*autocomplete="email"/i);
    expect(html).toContain('maxLength="254"');
    expect(html).toContain('aria-describedby="review-email-hint"');
    expect(html).not.toContain("aria-invalid");
  });

  it("shows its error under it, announced and tied to the field", () => {
    const html = render("Adresa nu este validă.");
    expect(html).toContain('aria-invalid="true"');
    expect(html).toContain('aria-describedby="review-email-hint review-email-error"');
    expect(html).toMatch(/<p id="review-email-error"[^>]*role="alert"[^>]*>Adresa nu este validă\.<\/p>/);
  });
});

describe("the station's reply under a review", () => {
  const render = (review: { station_reply?: string | null; station_reply_at?: string | null }, stationTitle?: string) =>
    renderToStaticMarkup(createElement(StationReply, { review, stationTitle }));

  it("is not there without a reply, or when staff hid it (null)", () => {
    expect(render({})).toBe("");
    expect(render({ station_reply: null, station_reply_at: null })).toBe("");
    expect(render({ station_reply: "  \n ", station_reply_at: "2026-12-10T09:00:00Z" })).toBe("");
  });

  it("has the heading, the date and the text", () => {
    const html = render({ station_reply: "Mulțumim!", station_reply_at: "2026-12-10T09:00:00Z" });
    expect(html).toContain(">Răspunsul postului</span>");
    expect(html).toContain('<time');
    expect(html).toContain('dateTime="2026-12-10T09:00:00Z"');
    expect(html).toContain("10 decembrie 2026");
    expect(html).toContain(">Mulțumim!</p>");
  });

  it("names the station where the list has room for it", () => {
    const html = render({ station_reply: "Mulțumim!", station_reply_at: "2026-12-10T09:00:00Z" }, "Radio Gosen");
    expect(html).toContain(">Răspunsul postului Radio Gosen</span>");
  });

  it("dates the reply in Romania's day, as the reviews are", () => {
    // 23:30 UTC on the 9th is already the 10th in Bucharest.
    const html = render({ station_reply: "Da.", station_reply_at: "2026-12-09T23:30:00Z" });
    expect(html).toContain("10 decembrie 2026");
  });

  it("shows the text as text: markup escaped, its line breaks kept", () => {
    const html = render({
      station_reply: 'Vă mulțumim!\nRevenim <b>mâine</b> <script>alert("x")</script>',
      station_reply_at: "2026-12-10T09:00:00Z",
    });
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("<b>");
    expect(html).toContain("&lt;script&gt;");
    expect(html).toContain("Vă mulțumim!\nRevenim &lt;b&gt;mâine&lt;/b&gt;");
  });

  it("goes without a date when none came with it", () => {
    const html = render({ station_reply: "Mulțumim!", station_reply_at: null });
    expect(html).not.toContain("<time");
    expect(html).toContain(">Mulțumim!</p>");
  });
});
