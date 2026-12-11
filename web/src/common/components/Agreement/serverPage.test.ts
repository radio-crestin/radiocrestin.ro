import { afterEach, describe, expect, it, vi } from "vitest";
import { stationCount } from "./copy";
import { loadServerPage, PAGE_HEADERS } from "./serverPage";

const CODE = "4stds8bfef";
const pageUrl = (path = `/actualizare-radio/radio-speranta/${CODE}/`) => new URL(`https://www.radiocrestin.ro${path}`);
const request = new Request("https://www.radiocrestin.ro/", { headers: { "CF-Connecting-IP": "203.0.113.7" } });

const ownerPage = {
  kind: "station",
  status: "opened",
  subject: { title: "Radio Speranța", thumbnail_url: "" },
  values: {},
  answer: null,
  consents: [],
  terms: {},
  owner: { name: "Asociația Speranța", values: {} },
  stations: [{ id: 1, slug: "a", title: "A", thumbnail_url: "", values: { name: "A" } }],
};

function answer(status: number, body: unknown = {}) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

describe("loadServerPage", () => {
  it("asks the API for the code's page, saying whose request it is, and titles the tab", async () => {
    const fetchMock = answer(200, ownerPage);
    const page = await loadServerPage(pageUrl(), request, "secret");
    expect(page.status).toBe(200);
    expect(page.code).toBe(CODE);
    expect(page.initial).toEqual({ status: "ok", page: ownerPage });
    expect(page.title).toBe("Actualizare date Asociația Speranța | Radio Creștin");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(`https://api.radiocrestin.ro/api/v1/agreements/${CODE}/`);
    expect(init.headers).toMatchObject({ "X-Agreement-Proxy-Key": "secret", "X-Agreement-Client-IP": "203.0.113.7" });
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  it("sends no proxy headers without the key", async () => {
    const fetchMock = answer(200, ownerPage);
    await loadServerPage(pageUrl(), request, undefined);
    expect(Object.keys(fetchMock.mock.calls[0][1].headers)).toEqual(["Accept"]);
  });

  it("reads ?cod= on the bare page", async () => {
    answer(200, ownerPage);
    expect((await loadServerPage(pageUrl(`/actualizare-radio/?cod=${CODE}`), request)).code).toBe(CODE);
  });

  it("answers a wrong or missing code with 404, without asking for a malformed one", async () => {
    answer(404);
    expect(await loadServerPage(pageUrl(), request)).toMatchObject({ status: 404, initial: { status: "not_found" } });
    const fetchMock = answer(200, ownerPage);
    const missing = await loadServerPage(pageUrl("/actualizare-radio/x/NOT_A-CODE/"), request);
    expect(missing).toMatchObject({ status: 404, code: null, title: null, initial: { status: "not_found" } });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("passes the API's trouble on: rate limits, errors and no answer", async () => {
    answer(429);
    expect(await loadServerPage(pageUrl(), request)).toMatchObject({ status: 429, initial: { status: "rate_limited" } });
    answer(503);
    expect(await loadServerPage(pageUrl(), request)).toMatchObject({ status: 502, initial: { status: "server" } });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    expect(await loadServerPage(pageUrl(), request)).toMatchObject({ status: 504, initial: { status: "network" } });
  });

  it("keeps the page out of caches and search engines and its address out of referrers", () => {
    expect(PAGE_HEADERS).toMatchObject({
      "Cache-Control": "private, no-store",
      "X-Robots-Tag": "noindex, nofollow",
      "Referrer-Policy": "no-referrer",
    });
  });
});

describe("stationCount", () => {
  it("counts stations as Romanian does", () => {
    expect([1, 2, 19, 20, 21, 100, 101, 119, 120].map(stationCount)).toEqual([
      "o stație",
      "2 stații",
      "19 stații",
      "20 de stații",
      "21 de stații",
      "100 de stații",
      "101 stații",
      "119 stații",
      "120 de stații",
    ]);
  });
});
