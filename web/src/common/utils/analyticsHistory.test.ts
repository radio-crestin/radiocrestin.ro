import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  changedPersonProperties,
  isFirstOpenThisVisit,
  rememberSentPersonProperties,
  sentPersonProperties,
  withOpenedStation,
} from "@/utils/analyticsHistory";

const fakeStorage = () => {
  const items = new Map<string, string>();
  return {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, value),
  };
};

describe("withOpenedStation", () => {
  it("adds a station the visit had not opened", () => {
    const first = withOpenedStation(null, "visit-1", "radio-gosen");
    expect(JSON.parse(first!)).toEqual({ session: "visit-1", slugs: ["radio-gosen"] });
    const second = withOpenedStation(first, "visit-1", "alt-fm");
    expect(JSON.parse(second!)).toEqual({ session: "visit-1", slugs: ["radio-gosen", "alt-fm"] });
  });

  it("says a station is already among them", () => {
    const stored = withOpenedStation(withOpenedStation(null, "visit-1", "radio-gosen"), "visit-1", "alt-fm");
    expect(withOpenedStation(stored, "visit-1", "radio-gosen")).toBeNull();
    expect(withOpenedStation(stored, "visit-1", "alt-fm")).toBeNull();
  });

  it("starts again in another visit", () => {
    const stored = withOpenedStation(null, "visit-1", "radio-gosen");
    expect(JSON.parse(withOpenedStation(stored, "visit-2", "radio-gosen")!)).toEqual({
      session: "visit-2",
      slugs: ["radio-gosen"],
    });
  });

  it("starts again from what it cannot read", () => {
    for (const stored of ["not json", "null", '{"session":"visit-1"}', '["radio-gosen"]']) {
      expect(JSON.parse(withOpenedStation(stored, "visit-1", "radio-gosen")!).slugs).toEqual(["radio-gosen"]);
    }
  });
});

describe("changedPersonProperties", () => {
  const sent = { favorite_stations: ["radio-gosen"], favorite_count: 1, station_sort: "recommended" };

  it("is everything for a browser that sent nothing", () => {
    expect(changedPersonProperties(null, sent)).toEqual(sent);
  });

  it("is nothing when every value was sent", () => {
    expect(changedPersonProperties(sent, { ...sent, favorite_stations: ["radio-gosen"] })).toBeNull();
  });

  it("is only what differs", () => {
    expect(
      changedPersonProperties(sent, {
        favorite_stations: ["radio-gosen", "alt-fm"],
        favorite_count: 2,
        station_sort: "recommended",
      }),
    ).toEqual({ favorite_stations: ["radio-gosen", "alt-fm"], favorite_count: 2 });
  });

  it("leaves alone what this page has nothing to say about", () => {
    // A direct visit names no traffic source: the one sent before stays
    expect(changedPersonProperties({ ...sent, last_traffic_source: "google" }, sent)).toBeNull();
    expect(changedPersonProperties({ ...sent, last_traffic_source: "google" }, { last_traffic_source: "whatsapp" }))
      .toEqual({ last_traffic_source: "whatsapp" });
  });
});

describe("in the browser's storage", () => {
  beforeEach(() => vi.stubGlobal("localStorage", fakeStorage()));
  afterEach(() => vi.unstubAllGlobals());

  it("a station is opened once per visit", () => {
    expect(isFirstOpenThisVisit("visit-1", "radio-gosen")).toBe(true);
    expect(isFirstOpenThisVisit("visit-1", "radio-gosen")).toBe(false);
    expect(isFirstOpenThisVisit("visit-1", "alt-fm")).toBe(true);
    expect(isFirstOpenThisVisit("visit-2", "radio-gosen")).toBe(true);
  });

  it("sent person properties add up", () => {
    expect(sentPersonProperties()).toBeNull();
    rememberSentPersonProperties({ favorite_count: 1, station_sort: "recommended" });
    rememberSentPersonProperties({ station_sort: "most_listened" });
    expect(sentPersonProperties()).toEqual({ favorite_count: 1, station_sort: "most_listened" });
  });
});

describe("without storage", () => {
  beforeEach(() => {
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("every open is reported and nothing counts as sent", () => {
    expect(isFirstOpenThisVisit("visit-1", "radio-gosen")).toBe(true);
    expect(isFirstOpenThisVisit("visit-1", "radio-gosen")).toBe(true);
    rememberSentPersonProperties({ favorite_count: 1 });
    expect(sentPersonProperties()).toBeNull();
  });
});
