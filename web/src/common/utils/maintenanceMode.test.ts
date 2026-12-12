import { describe, expect, it } from "vitest";
import { withoutLiveMetadata } from "@/utils";
import { stationsAnswer } from "@/hooks/useUpdateStationsMetadata";
import type { IStation } from "@/models/Station";

const INFO = { message: "În mentenanță", messages: {}, retryAfterSeconds: 300, until: null };

const live = {
  id: 1,
  slug: "radio-a",
  title: "Radio A",
  total_listeners: 42,
  uptime: { is_up: false, latency_ms: 30, timestamp: "2026-12-12T10:00:00Z" },
  now_playing: {
    id: 7,
    timestamp: "2026-12-12T10:00:00Z",
    song: {
      id: 9,
      name: "Cântec",
      thumbnail_url: "https://cdn/song.jpg",
      artist: { id: 3, name: "Artist", thumbnail_url: "https://cdn/artist.jpg" },
    },
  },
  reviews_stats: { number_of_reviews: 4, average_rating: 4.5 },
  station_streams: [{ type: "HLS", stream_url: "https://hls/index.m3u8", order: 0 }],
} as unknown as IStation;

describe("withoutLiveMetadata (stations while the API is in maintenance)", () => {
  it("drops the song, the listeners and the offline marker, keeping the song's structure", () => {
    const [station] = withoutLiveMetadata([live]);
    expect(station.total_listeners).toBe(0);
    expect(station.uptime.is_up).toBe(true);
    expect(station.now_playing.song).toMatchObject({
      id: 9,
      name: "",
      thumbnail_url: null,
      artist: { id: 3, name: "", thumbnail_url: null },
    });
  });

  it("keeps what the bundled station list carries: streams, ratings, title", () => {
    const [station] = withoutLiveMetadata([live]);
    expect(station.station_streams).toBe(live.station_streams);
    expect(station.reviews_stats).toBe(live.reviews_stats);
    expect(station.title).toBe("Radio A");
  });

  it("never mutates, and keeps the array when nothing changes", () => {
    const once = withoutLiveMetadata([live]);
    expect(live.now_playing.song.name).toBe("Cântec");
    expect(withoutLiveMetadata(once)).toBe(once);
  });

  it("copes with stations without a song, artist or uptime", () => {
    const bare = { id: 2, slug: "b", total_listeners: 3, now_playing: null, uptime: null } as unknown as IStation;
    const [station] = withoutLiveMetadata([bare]);
    expect(station).toMatchObject({ total_listeners: 0, now_playing: null, uptime: null });
  });
});

describe("stationsAnswer (entering and leaving maintenance mode)", () => {
  it("enters maintenance when the API says so", () => {
    expect(stationsAnswer({ fromApi: false, maintenance: INFO }, false)).toBe("maintenance");
    expect(stationsAnswer({ fromApi: false, maintenance: INFO }, true)).toBe("maintenance");
  });

  it("stays as is in maintenance when the API can't be reached at all", () => {
    expect(stationsAnswer({ fromApi: false, maintenance: null }, true)).toBe("keep");
  });

  it("applies the first normal answer, which ends maintenance", () => {
    expect(stationsAnswer({ fromApi: true, maintenance: null }, true)).toBe("apply");
  });

  it("outside maintenance, behaves as before: an outage still applies the fallback", () => {
    expect(stationsAnswer({ fromApi: false, maintenance: null }, false)).toBe("apply");
    expect(stationsAnswer({ fromApi: true, maintenance: null }, false)).toBe("apply");
  });
});
