import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/utils/posthog", () => ({ captureException: vi.fn() }));

import { startStationsPolling } from "@/hooks/useUpdateStationsMetadata";
import type { IMaintenance } from "@/services/maintenance";
import type { IStation } from "@/models/Station";

// The real poller and services against an API that behaves like the backend:
// a request for changes returns the stations whose song started in the 60 s
// before `changes_from_timestamp`, or later (CHANGES_LOOKBACK_SECONDS).

const START = Date.UTC(2026, 11, 23, 10, 0, 0);
const SECOND = 1000;

/** Station id → its songs, by the second (since START) they start. */
const SONGS: Record<number, [number, string][]> = {
  1: [[-1000, "A1"]], // never changes
  2: [[-500, "B1"], [70, "B2"]],
  3: [[-500, "C1"], [35, "C2"], [400, "C3"]],
};

const songAt = (id: number, at: number) => SONGS[id].filter(([from]) => from <= at).at(-1)!;
const station = (id: number, name: string) =>
  ({ id, slug: `s${id}`, title: `S${id}`, station_streams: [], now_playing: { song: { id: 0, name, artist: null } } }) as unknown as IStation;
/** The page as the build ships it: no songs. */
const built = () => [1, 2, 3].map((id) => station(id, ""));

const elapsed = () => (Date.now() - START) / SECOND;

let requests: { at: number; kind: "list" | "metadata"; since: number | null }[];
/** Whether the API fails a request now. */
let isDown: (kind: "list" | "metadata") => boolean;
let onRequest: (() => Promise<void> | undefined) | null;
let page: ReturnType<typeof makePage>;
let stop: () => void;

const answer = (data: unknown) => ({ ok: true, status: 200, text: async () => JSON.stringify({ data }) }) as Response;

const api = async (url: string): Promise<Response> => {
  const { pathname, searchParams } = new URL(url);
  const kind = pathname.endsWith("/stations") ? "list" : "metadata";
  const from = searchParams.get("changes_from_timestamp");
  const since = from === null ? null : Number(from) - START / SECOND;
  requests.push({ at: elapsed(), kind, since });
  await onRequest?.();
  if (isDown(kind)) throw new TypeError("Failed to fetch");
  const at = Number(searchParams.get("timestamp")) - START / SECOND;
  const stations = [1, 2, 3]
    .filter((id) => since === null || songAt(id, at)[0] > since - 60)
    .map((id) => {
      const [startedAt, name] = songAt(id, at);
      return { ...station(id, name), now_playing: { song: { id: startedAt, name, artist: null } } };
    });
  return answer(kind === "list" ? { stations, station_groups: [] } : { stations_metadata: stations });
};

const makePage = () => ({
  stationsRef: { current: built() },
  maintenanceRef: { current: null as IMaintenance | null },
  lastMaintenanceCheck: { current: 0 },
  show(stations: IStation[]) {
    this.stationsRef.current = stations;
  },
  enterMaintenance(info: IMaintenance) {
    this.maintenanceRef.current = info;
  },
  leaveMaintenance() {
    this.maintenanceRef.current = null;
  },
});

const songs = () => page.stationsRef.current.map((s) => s.now_playing?.song?.name).join(" ");
const until = (second: number) => vi.advanceTimersByTimeAsync(second * SECOND - (Date.now() - START));
const listsAt = () => requests.filter((r) => r.kind === "list").map((r) => r.at);

beforeEach(() => {
  vi.useFakeTimers({ now: START });
  vi.stubGlobal("window", new EventTarget());
  vi.stubGlobal("document", Object.assign(new EventTarget(), { visibilityState: "visible" }));
  vi.stubGlobal("fetch", vi.fn(api));
  requests = [];
  isDown = () => false;
  onRequest = null;
  page = makePage();
});

const start = () => {
  stop = startStationsPolling(page);
};

afterEach(() => {
  stop();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("startStationsPolling", () => {
  it("loads the list once, then only asks for changes", async () => {
    start();
    await until(1);
    expect(songs()).toBe("A1 B1 C1");
    await until(100);
    expect(songs()).toBe("A1 B2 C2");
    expect(listsAt()).toEqual([0]);
    expect(requests.at(-1)).toEqual({ at: 100, kind: "metadata", since: 90 });
  });

  it("asks for the list again after 2 s when the first request fails", async () => {
    isDown = () => elapsed() < 1;
    start();
    await until(1);
    expect(page.stationsRef.current).toEqual(built());
    await until(3);
    expect(songs()).toBe("A1 B1 C1");
    expect(listsAt()).toEqual([0, 2]);
  });

  it("keeps asking while the page loads offline, and recovers without a reload", async () => {
    isDown = () => elapsed() < 60;
    start();
    await until(59);
    expect(page.stationsRef.current).toEqual(built());
    await until(61);
    expect(songs()).toBe("A1 B1 C2");
    await until(120);
    expect(listsAt()).toEqual([0, 2, 7, 17, 47, 107]);
  });

  it("asks for the list again at most five times, then only every 5 minutes", async () => {
    isDown = () => elapsed() < 715;
    start();
    await until(714);
    expect(listsAt()).toEqual([0, 2, 7, 17, 47, 107, 410, 710]);
    // The songs don't wait for the list
    await until(721);
    expect(songs()).toBe("A1 B2 C3");
    expect(listsAt()).toHaveLength(8);
    await until(1011);
    expect(listsAt().slice(8)).toEqual([1010]);
  });

  it("asks for the list at once when the connection comes back after the last retry", async () => {
    isDown = () => elapsed() < 200;
    start();
    await until(204);
    window.dispatchEvent(new Event("online"));
    await until(205);
    expect(listsAt()).toEqual([0, 2, 7, 17, 47, 107, 204]);
  });

  it("shows the songs from the metadata alone while the list keeps failing", async () => {
    isDown = (kind) => kind === "list";
    start();
    await until(11);
    expect(songs()).toBe("A1 B1 C1");
    expect(requests.find((r) => r.kind === "metadata")?.since).toBeNull();
  });

  it("keeps the page when the 5-minute refresh fails, and asks for it again", async () => {
    isDown = (kind) => kind === "list" && elapsed() >= 290 && elapsed() < 305;
    start();
    await until(299);
    const before = page.stationsRef.current;
    await until(304);
    expect(page.stationsRef.current).toBe(before);
    expect(songs()).toBe("A1 B2 C2");
    await until(310);
    expect(listsAt()).toEqual([0, 300, 302, 307]);
  });

  it("brings what changed during an outage longer than the API looks back", async () => {
    isDown = () => elapsed() >= 25 && elapsed() < 175;
    start();
    await until(174);
    expect(songs()).toBe("A1 B1 C1");
    await until(181);
    expect(songs()).toBe("A1 B2 C2");
    expect(requests.at(-1)).toMatchObject({ at: 180, since: 20 });
  });

  it("asks at once when the connection comes back", async () => {
    isDown = () => elapsed() < 20;
    start();
    await until(21);
    const asked = requests.length;
    window.dispatchEvent(new Event("online"));
    await until(21.1);
    expect(requests.length).toBe(asked + 1);
    expect(songs()).toBe("A1 B1 C1");
  });

  it("asks at once when the tab comes back after a while, not on a quick switch", async () => {
    isDown = () => elapsed() >= 5 && elapsed() < 82;
    start();
    await until(1);
    document.dispatchEvent(new Event("visibilitychange"));
    await until(2);
    expect(requests).toHaveLength(1);
    await until(83);
    document.dispatchEvent(new Event("visibilitychange"));
    await until(83.1);
    expect(requests.at(-1)?.at).toBe(83);
    expect(songs()).toBe("A1 B2 C2");
  });

  it("never runs two polls at once on a connection that hangs", async () => {
    start();
    await until(1);
    let release = () => {};
    onRequest = () => new Promise<void>((resolve) => (release = resolve));
    await until(45);
    expect(requests).toHaveLength(2);
    onRequest = null;
    release();
    await until(51);
    expect(songs()).toBe("A1 B1 C2");
  });

  it("in maintenance asks for the list once a minute, and its answer ends it", async () => {
    page.maintenanceRef.current = { message: "", messages: {}, retryAfterSeconds: null, until: null };
    page.lastMaintenanceCheck.current = START;
    isDown = () => elapsed() < 100;
    start();
    await until(100);
    expect(requests.map((r) => [r.kind, r.at])).toEqual([["list", 0], ["list", 60]]);
    await until(121);
    expect(page.maintenanceRef.current).toBeNull();
    expect(songs()).toBe("A1 B2 C2");
  });

  it("stops asking once stopped", async () => {
    isDown = () => true;
    start();
    await until(1);
    stop();
    const asked = requests.length;
    window.dispatchEvent(new Event("online"));
    await until(60);
    expect(requests).toHaveLength(asked);
  });
});
