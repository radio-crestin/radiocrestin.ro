import { getStationSongHistory, type ISongHistoryItem } from "@/services/getStations";
import { romanianMidnight } from "./days";

export interface IPlayedSong {
  id: number;
  name: string;
  artist: string;
  thumbnail_url: string | null;
  plays: number;
  /** How many stations played it. */
  stations: number;
}

/**
 * The songs most stations played, then the most played: one station repeating
 * an album doesn't fill the list. Only songs with an artist: station names,
 * jingles and shows come without one.
 */
export const rankSongs = (histories: ISongHistoryItem[][], shown = 10): IPlayedSong[] => {
  const songs = new Map<number, IPlayedSong>();
  for (const history of histories) {
    const here = new Set<number>();
    for (const { song } of history) {
      if (!song?.artist?.name) continue;
      const played = songs.get(song.id) ?? {
        id: song.id,
        name: song.name,
        artist: song.artist.name,
        thumbnail_url: song.thumbnail_url,
        plays: 0,
        stations: 0,
      };
      played.plays += 1;
      if (!here.has(song.id)) played.stations += 1;
      here.add(song.id);
      songs.set(song.id, played);
    }
  }
  return [...songs.values()]
    .sort((a, b) => b.stations - a.stations || b.plays - a.plays || a.name.localeCompare(b.name, "ro"))
    .slice(0, shown);
};

/** Yesterday's most played songs on these stations; null when the API gave none of their histories. */
export const loadYesterdaySongs = async (slugs: string[], now: Date): Promise<IPlayedSong[] | null> => {
  const midnight = romanianMidnight(now);
  // 24 hours, the most the API gives at once
  const pages = await Promise.all(slugs.map((slug) => getStationSongHistory(slug, midnight - 24 * 3600, midnight)));
  const histories = pages.flatMap((page) => (page ? [page.history] : []));
  return histories.length ? rankSongs(histories) : null;
};
