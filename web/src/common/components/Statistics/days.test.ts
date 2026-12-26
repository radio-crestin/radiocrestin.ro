import { afterEach, describe, expect, it, vi } from "vitest";
import { getStationsMetadata, type IStationMetadata } from "@/services/getStations";
import { listenersAt, loadDays, romanianMidnight } from "./days";

vi.mock("@/services/getStations", () => ({ getStationsMetadata: vi.fn() }));

const seconds = (iso: string) => Date.parse(iso) / 1000;
const station = (id: number, started: string, listeners: number | null) =>
  ({ id, now_playing: { timestamp: started, listeners } }) as unknown as IStationMetadata;

describe("romanianMidnight", () => {
  it("begins the day in Romania, in winter and in summer", () => {
    expect(romanianMidnight(new Date("2026-12-23T16:30:00Z"))).toBe(seconds("2026-12-22T22:00:00Z"));
    expect(romanianMidnight(new Date("2026-07-01T16:30:00Z"))).toBe(seconds("2026-06-30T21:00:00Z"));
    // Already tomorrow there
    expect(romanianMidnight(new Date("2026-12-23T22:30:00Z"))).toBe(seconds("2026-12-23T22:00:00Z"));
  });

  it("goes back whole days, also over a clock change", () => {
    expect(romanianMidnight(new Date("2026-12-01T10:00:00Z"), 1)).toBe(seconds("2026-11-29T22:00:00Z"));
    // Romania went back to winter time on 25 October 2026
    expect(romanianMidnight(new Date("2026-10-26T10:00:00Z"), 1)).toBe(seconds("2026-10-24T21:00:00Z"));
  });
});

describe("listenersAt", () => {
  const moment = seconds("2026-12-22T10:00:00Z");
  const earlier = "2026-12-22T09:57:00Z";
  const later = "2026-12-23T16:00:00Z";

  it("adds the stations up; one that reports no count adds nothing", () => {
    expect(listenersAt([station(1, earlier, 40), station(2, earlier, null), station(3, earlier, 2)], moment)).toBe(42);
  });

  it("leaves out a station answered with what plays now", () => {
    expect(listenersAt([station(1, earlier, 40), station(2, earlier, 2), station(3, later, 500)], moment)).toBe(42);
  });

  it("knows nothing of a moment the API no longer keeps", () => {
    expect(listenersAt([station(1, earlier, 40), station(2, later, 2), station(3, later, 500)], moment)).toBeNull();
    expect(listenersAt([], moment)).toBeNull();
  });
});

describe("loadDays", () => {
  const ask = vi.mocked(getStationsMetadata);
  afterEach(() => ask.mockReset());

  it("asks once for each hour of yesterday and of today so far", async () => {
    ask.mockImplementation(async (_, moment) => [station(1, "2026-01-01T00:00:00Z", moment! % 86400 / 3600)]);
    const now = new Date("2026-12-23T01:30:00Z"); // 3:30 there

    const days = await loadDays(now);

    expect(days!.yesterday).toHaveLength(25);
    expect(days!.yesterday.slice(0, 4)).toEqual([22, 23, 0, 1]);
    expect(days!.today).toEqual([22, 23, 0, 1]);
    expect(days!.yesterday[24]).toBe(days!.today[0]);
    expect(ask).toHaveBeenCalledTimes(28);
    await loadDays(now);
    expect(ask).toHaveBeenCalledTimes(28);
  });

  it("waits for an hour to settle, and asks again for one that failed", async () => {
    ask.mockResolvedValue(null);
    // A minute past ten there: ten o'clock's answer would still hold our own listeners
    expect(await loadDays(new Date("2026-11-11T08:01:00Z"))).toBeNull();
    expect(ask).toHaveBeenCalledTimes(24 + 10);
    await loadDays(new Date("2026-11-11T08:02:00Z"));
    expect(ask).toHaveBeenCalledTimes(34 + 35);
  });
});
