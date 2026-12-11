// The station's reply under a review (the lists), as the reviews API contract has it.
// Layout and both themes are checked in the browser.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import StationReply from "./StationReply";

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
    expect(html).toContain(">Răspunsul stației</span>");
    expect(html).toContain('<time');
    expect(html).toContain('dateTime="2026-12-10T09:00:00Z"');
    expect(html).toContain("10 decembrie 2026");
    expect(html).toContain(">Mulțumim!</p>");
  });

  it("names the station where the list has room for it", () => {
    const html = render({ station_reply: "Mulțumim!", station_reply_at: "2026-12-10T09:00:00Z" }, "Radio Gosen");
    expect(html).toContain(">Răspunsul stației Radio Gosen</span>");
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
