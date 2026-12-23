import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

// Mock PostHog so we can assert which errors get reported vs swallowed.
const { captureExceptionMock } = vi.hoisted(() => ({
  captureExceptionMock: vi.fn(),
}));
vi.mock("@/utils/posthog", () => ({
  captureException: captureExceptionMock,
}));

import {
  getStations,
  getStationsMetadata,
  getStationReviews,
  getStationSongHistory,
  getStationSongHistoryWithRetry,
  isShownOnWeb,
  isTransientHttpStatus,
} from "@/services/getStations";
import { onMaintenance, type IMaintenance } from "@/services/maintenance";

// Minimal Response-like object. `text()` returns the raw body; `json()` is
// intentionally NOT used by the code under test anymore (it parses text itself).
const makeResponse = (status: number, body: string): Response =>
  ({
    ok: status >= 200 && status < 300,
    status,
    text: async () => body,
    json: async () => JSON.parse(body),
  }) as unknown as Response;

const setFetch = (impl: (url: string) => Promise<Response>) => {
  (globalThis as any).fetch = vi.fn(impl);
  return (globalThis as any).fetch as ReturnType<typeof vi.fn>;
};

beforeEach(() => {
  captureExceptionMock.mockReset();
});
afterEach(() => {
  vi.restoreAllMocks();
});

describe("isTransientHttpStatus", () => {
  it("treats 5xx, 429, 408, 425 as transient", () => {
    for (const s of [500, 502, 503, 504, 429, 408, 425]) {
      expect(isTransientHttpStatus(s)).toBe(true);
    }
  });
  it("does NOT treat 2xx/4xx (other than the above) as transient", () => {
    for (const s of [200, 204, 400, 401, 403, 404, 410]) {
      expect(isTransientHttpStatus(s)).toBe(false);
    }
  });
});

describe("getStations", () => {
  it("returns fallback WITHOUT reporting on upstream 503 (nginx hiccup)", async () => {
    setFetch(async () => makeResponse(503, "<html>503 Service Temporarily Unavailable</html>"));
    const result = await getStations();
    expect(Array.isArray(result.stations)).toBe(true);
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });

  it("returns fallback WITHOUT reporting when a 200 body is not JSON (SyntaxError fix)", async () => {
    setFetch(async () => makeResponse(200, "<html>I am not JSON</html>"));
    const result = await getStations();
    expect(Array.isArray(result.stations)).toBe(true);
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });

  it("DOES report a genuine non-transient failure (e.g. 404)", async () => {
    setFetch(async () => makeResponse(404, "nope"));
    await getStations();
    expect(captureExceptionMock).toHaveBeenCalledTimes(1);
  });

  it("returns parsed stations on success", async () => {
    setFetch(async () =>
      makeResponse(
        200,
        JSON.stringify({ data: { stations: [{ id: 1, slug: "a" }], station_groups: [{ id: 9 }] } }),
      ),
    );
    const result = await getStations();
    expect(result.stations).toHaveLength(1);
    expect(result.station_groups).toEqual([{ id: 9 }]);
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });
});

describe("getStations in the browser", () => {
  it("brings no bundled stations on a failure: the page keeps its own", async () => {
    vi.stubGlobal("window", {});
    setFetch(async () => makeResponse(503, "down"));
    expect(await getStations()).toMatchObject({ stations: [], fromApi: false, maintenance: null });
    vi.unstubAllGlobals();
  });
});

describe("getStationsMetadata", () => {
  it("returns null (failed, not \"nothing changed\") without reporting on 503", async () => {
    setFetch(async () => makeResponse(503, "<html>503</html>"));
    expect(await getStationsMetadata()).toBeNull();
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });

  it("returns null without reporting on a non-JSON 200 body", async () => {
    setFetch(async () => makeResponse(200, "<html>not json</html>"));
    expect(await getStationsMetadata()).toBeNull();
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });

  it("returns null without reporting on 400 (clock skew)", async () => {
    setFetch(async () => makeResponse(400, "bad request"));
    expect(await getStationsMetadata()).toBeNull();
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });

  it("returns parsed metadata on success", async () => {
    setFetch(async () =>
      makeResponse(200, JSON.stringify({ data: { stations_metadata: [{ id: 1 }] } })),
    );
    expect(await getStationsMetadata()).toEqual([{ id: 1 }]);
  });

  it("returns [] when nothing changed, null when the answer has no data", async () => {
    setFetch(async () => makeResponse(200, JSON.stringify({ data: { stations_metadata: [] } })));
    expect(await getStationsMetadata()).toEqual([]);
    setFetch(async () => makeResponse(200, JSON.stringify({ data: null, errors: [{ message: "x" }] })));
    expect(await getStationsMetadata()).toBeNull();
  });
});

describe("getStationSongHistory", () => {
  it("returns null without reporting on 502", async () => {
    setFetch(async () => makeResponse(502, "<html>502</html>"));
    expect(await getStationSongHistory("radio-a")).toBeNull();
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });
});

describe("getStationSongHistoryWithRetry", () => {
  const PAGE = { station_id: 1, history: [] };
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it("asks again until it gets an answer", async () => {
    let asked = 0;
    const fetchMock = setFetch(async () =>
      ++asked < 3
        ? makeResponse(503, "down")
        : makeResponse(200, JSON.stringify({ data: { stations_metadata_history: PAGE } })),
    );
    const result = getStationSongHistoryWithRetry("radio-a", 1, 2);
    await vi.advanceTimersByTimeAsync(4000);
    expect(await result).toEqual(PAGE);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("gives up after three requests, or when nobody waits anymore", async () => {
    let fetchMock = setFetch(async () => makeResponse(503, "down"));
    const result = getStationSongHistoryWithRetry("radio-a", 1, 2);
    await vi.advanceTimersByTimeAsync(4000);
    expect(await result).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(3);

    fetchMock = setFetch(async () => makeResponse(503, "down"));
    expect(await getStationSongHistoryWithRetry("radio-a", 1, 2, () => false)).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("getStationReviews", () => {
  it("DOES fetch for stationId=0 (aripi-spre-cer is station 0)", async () => {
    const fetchMock = setFetch(async () =>
      makeResponse(200, JSON.stringify({ data: { reviews: [{ id: 5, stars: 5 }] } })),
    );
    expect(await getStationReviews(0)).toEqual([{ id: 5, stars: 5 }]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("does NOT fetch for negative / NaN station ids", async () => {
    const fetchMock = setFetch(async () => makeResponse(200, "{}"));
    expect(await getStationReviews(-5)).toEqual([]);
    expect(await getStationReviews(NaN)).toEqual([]);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("returns [] without reporting on 503 (the dominant getStationReviews error)", async () => {
    setFetch(async () => makeResponse(503, "<html>503</html>"));
    expect(await getStationReviews(61)).toEqual([]);
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });

  it("reports a genuine non-transient failure (404)", async () => {
    setFetch(async () => makeResponse(404, "missing"));
    expect(await getStationReviews(61)).toEqual([]);
    expect(captureExceptionMock).toHaveBeenCalledTimes(1);
  });

  it("returns parsed reviews on success", async () => {
    setFetch(async () =>
      makeResponse(200, JSON.stringify({ data: { reviews: [{ id: 1, stars: 5 }] } })),
    );
    expect(await getStationReviews(61)).toEqual([{ id: 1, stars: 5 }]);
  });
});

describe("an API in maintenance (Cloudflare's 404 JSON)", () => {
  const MAINTENANCE_BODY = JSON.stringify({
    error: "maintenance",
    message: "Serverele Radio Creștin sunt în mentenanță.",
    messages: { ro: "Serverele Radio Creștin sunt în mentenanță.", en: "Under maintenance." },
    retry_after_seconds: 300,
    until: null,
    data: null,
    errors: [{ message: "…", extensions: { code: "SERVICE_UNAVAILABLE", maintenance: true } }],
  });
  const reported = vi.fn<(info: IMaintenance) => void>();
  let stop: () => void;
  beforeEach(() => {
    reported.mockReset();
    stop = onMaintenance(reported);
  });
  afterEach(() => stop());

  it("getStations: the bundled stations, the maintenance, nothing sent to PostHog", async () => {
    setFetch(async () => makeResponse(404, MAINTENANCE_BODY));
    const result = await getStations();
    expect(result.stations.length).toBeGreaterThan(0);
    expect(result.fromApi).toBe(false);
    expect(result.maintenance?.messages.en).toBe("Under maintenance.");
    expect(reported).toHaveBeenCalledTimes(1);
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });

  it("getStations: a 200 with the maintenance body counts too", async () => {
    setFetch(async () => makeResponse(200, MAINTENANCE_BODY));
    const result = await getStations();
    expect(result.maintenance).not.toBeNull();
    expect(result.fromApi).toBe(false);
  });

  it("getStations: a 5xx, a timeout or another 404 is not maintenance", async () => {
    setFetch(async () => makeResponse(503, "<html>503</html>"));
    expect((await getStations()).maintenance).toBeNull();
    setFetch(async () => makeResponse(404, '{"detail":"Not found."}'));
    expect((await getStations()).maintenance).toBeNull();
    setFetch(async () => {
      throw new DOMException("The operation timed out.", "TimeoutError");
    });
    const timedOut = await getStations();
    expect(timedOut.maintenance).toBeNull();
    expect(timedOut.fromApi).toBe(false);
    expect(reported).not.toHaveBeenCalled();
  });

  it("getStations: a normal answer is fromApi, without maintenance", async () => {
    setFetch(async () => makeResponse(200, JSON.stringify({ data: { stations: [{ id: 1, slug: "a" }] } })));
    expect(await getStations()).toMatchObject({ fromApi: true, maintenance: null });
  });

  it("metadata, song history and reviews: empty, reported, nothing sent to PostHog", async () => {
    setFetch(async () => makeResponse(404, MAINTENANCE_BODY));
    expect(await getStationsMetadata()).toBeNull();
    expect(await getStationSongHistory("radio-a")).toBeNull();
    expect(await getStationReviews(61)).toEqual([]);
    expect(reported).toHaveBeenCalledTimes(3);
    expect(captureExceptionMock).not.toHaveBeenCalled();
  });
});

describe("isShownOnWeb", () => {
  it("shows a station whose platforms include the website, or that has no platforms field", () => {
    expect(isShownOnWeb({ platforms: ["web", "ios"] })).toBe(true);
    expect(isShownOnWeb({})).toBe(true);
    expect(isShownOnWeb({ platforms: ["apple_tv"] })).toBe(false);
    expect(isShownOnWeb({ platforms: [] })).toBe(false);
  });

  it("leaves stations not shown on the website out of getStations", async () => {
    const body = JSON.stringify({
      data: {
        stations: [
          { id: 1, slug: "a", platforms: ["web"] },
          { id: 2, slug: "b", platforms: ["ios"] },
          { id: 3, slug: "c" },
        ],
        station_groups: [],
      },
    });
    setFetch(async () => makeResponse(200, body));
    const { stations } = await getStations();
    expect(stations.map((s: { slug: string }) => s.slug)).toEqual(["a", "c"]);
  });
});
