import { describe, expect, it } from "vitest";
import type { ISongHistoryItem } from "@/services/getStations";
import { rankSongs } from "./songs";

const play = (id: number, artist: string | null = "Artist") =>
  ({
    timestamp: "2026-12-22T10:00:00Z",
    listeners: 1,
    song: { id, name: `Song ${id}`, thumbnail_url: null, artist: artist && { id: 1, name: artist, thumbnail_url: null } },
  }) as ISongHistoryItem;

describe("rankSongs", () => {
  it("puts first the songs most stations played, then the most played", () => {
    const ranked = rankSongs([[play(1), play(1), play(1), play(1), play(2), play(3)], [play(2), play(3), play(3)]]);
    expect(ranked.map(({ id, stations, plays }) => [id, stations, plays])).toEqual([
      [3, 2, 3],
      [2, 2, 2],
      [1, 1, 4],
    ]);
  });

  it("leaves out what has no artist, and silence", () => {
    expect(rankSongs([[play(1, null), { timestamp: "", listeners: null, song: null }]])).toEqual([]);
  });

  it("keeps the first ten", () => {
    expect(rankSongs([Array.from({ length: 15 }, (_, i) => play(i + 1))])).toHaveLength(10);
  });
});
