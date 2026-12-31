// A song shared from the apps: `/<station-slug>/melodie/<song-id>/`, the
// station's page showing the song heard on it. Pure helpers shared by the
// page (SharedSong) and the Worker that gives these links their preview
// (worker/index.ts), so both read and build the links the same way.

export const SONG_SEGMENT = "melodie";

// stationTitle() in seo.ts writes every station page's <title> this way;
// the Worker reads the station's name back from it.
export const STATION_TITLE_SUFFIX = " live | Ascultă Radio Creștin online";

// PUBLIC_GRAPHQL_URL (build time) points it at a local backend, as PUBLIC_API_BASE does for the rest (services/http.ts).
const GRAPHQL_URL: string =
  import.meta.env.PUBLIC_GRAPHQL_URL || "https://api.radiocrestin.ro/v1/graphql";
const SLUG = /^[a-z0-9][a-z0-9-]*$/i;

export interface SharedSong {
  id: number;
  name: string;
  artist: string;
  /** The song's artwork, else its artist's picture; null with neither. */
  artworkUrl: string | null;
  /** The song's own YouTube video; null when the API knows none. */
  youtubeUrl: string | null;
}

export interface SongLink {
  stationSlug: string;
  songId: number;
}

const songId = (text: string | null | undefined): number | null => {
  if (!text || !/^\d{1,10}$/.test(text)) return null;
  const id = Number(text);
  return id > 0 ? id : null;
};

/** The song path's station and song, with or without its trailing slash. */
export const parseSongPath = (pathname: string): SongLink | null => {
  const parts = pathname.split("/").filter(Boolean);
  if (parts.length !== 3 || parts[1] !== SONG_SEGMENT || !SLUG.test(parts[0])) return null;
  const id = songId(parts[2]);
  return id ? { stationSlug: parts[0], songId: id } : null;
};

/**
 * The song a station page opens with: the song path, or `?song=<id>` on the
 * station's own page (the form `astro dev` can serve, which has no Worker).
 */
export const parseSongLink = (pathname: string, search: string): SongLink | null => {
  const fromPath = parseSongPath(pathname);
  if (fromPath) return fromPath;
  const parts = pathname.split("/").filter(Boolean);
  const id = songId(new URLSearchParams(search).get("song"));
  return parts.length === 1 && SLUG.test(parts[0]) && id
    ? { stationSlug: parts[0], songId: id }
    : null;
};

export const songPath = ({ stationSlug, songId }: SongLink) =>
  `/${stationSlug}/${SONG_SEGMENT}/${songId}/`;

/** YouTube's results for "title artist", the search the apps open too. */
export const youtubeSearchUrl = (title: string, artist: string) => {
  const query = [title, artist].map((s) => s.trim()).filter(Boolean).join(" ");
  return `https://www.youtube.com/results?search_query=${encodeURIComponent(query)}`;
};

const YOUTUBE_HOSTS = new Set([
  "youtube.com",
  "www.youtube.com",
  "m.youtube.com",
  "music.youtube.com",
  "youtu.be",
]);

/** `url` when it is an https link on YouTube, else null: a song's link is only ever followed there. */
export const youtubeVideoUrl = (url: unknown): string | null => {
  if (typeof url !== "string") return null;
  try {
    const parsed = new URL(url.trim());
    return parsed.protocol === "https:" && YOUTUBE_HOSTS.has(parsed.hostname) ? parsed.href : null;
  } catch {
    return null;
  }
};

export interface SongYoutubeLink {
  url: string;
  /** True for the song's own video, false for a search. */
  isVideo: boolean;
}

/**
 * Where a song's YouTube button goes: its own video when the API sends
 * `youtube_url`, else YouTube's results for "title artist".
 */
export const songYoutubeLink = (
  title: string,
  artist: string,
  youtubeUrl?: string | null,
): SongYoutubeLink => {
  const video = youtubeVideoUrl(youtubeUrl);
  return video
    ? { url: video, isVideo: true }
    : { url: youtubeSearchUrl(title, artist), isVideo: false };
};

/** "Song – Artist pe Station", the shared link's title. */
export const songShareTitle = (song: SharedSong, stationTitle: string) => {
  const name = song.artist ? `${song.name} – ${song.artist}` : song.name;
  return stationTitle ? `${name} pe ${stationTitle}` : name;
};

export const songShareDescription = (stationTitle: string) =>
  `Melodie auzită pe ${stationTitle || "Radio Creștin"}. Ascultă postul în direct pe Radio Creștin sau caută melodia pe YouTube.`;

/** The station's name in its page's <title>, or "" for another title. */
export const stationTitleFromPageTitle = (pageTitle: string) => {
  const title = pageTitle.trim();
  return title.endsWith(STATION_TITLE_SUFFIX) ? title.slice(0, -STATION_TITLE_SUFFIX.length) : "";
};

const SONG_FIELDS = "id name thumbnail_url artist { name thumbnail_url }";

/** The public GraphQL API's song by id, as a cacheable GET. */
export const songQueryUrl = (id: number, withYoutubeUrl = true) => {
  const fields = withYoutubeUrl ? `${SONG_FIELDS} youtube_url` : SONG_FIELDS;
  const query = `{ songs_by_pk(id: ${Math.trunc(id)}) { ${fields} } }`;
  return `${GRAPHQL_URL}?query=${encodeURIComponent(query)}`;
};

/** Whether the API refused the query for not knowing `youtube_url` yet. */
const lacksYoutubeUrl = (body: unknown) =>
  ((body as { errors?: { message?: unknown }[] } | null)?.errors ?? []).some(
    (error) => typeof error?.message === "string" && error.message.includes("youtube_url"),
  );

/**
 * The song `id` from the public API, each answer read by `getJson` (null
 * when unreachable). An API from before `youtube_url` refuses the query that
 * names it; the song is then asked for without it.
 */
export const fetchSharedSong = async (
  id: number,
  getJson: (url: string) => Promise<unknown>,
): Promise<SharedSong | null> => {
  const body = await getJson(songQueryUrl(id));
  return songFromResponse(lacksYoutubeUrl(body) ? await getJson(songQueryUrl(id, false)) : body);
};

const text = (value: unknown) => (typeof value === "string" ? value.trim() : "");

/** The song in a `songs_by_pk` answer; null when it has none or no name. */
export const songFromResponse = (body: unknown): SharedSong | null => {
  const song = (body as { data?: { songs_by_pk?: Record<string, unknown> | null } })?.data
    ?.songs_by_pk;
  if (!song || typeof song.id !== "number" || !text(song.name)) return null;
  const artist = (song.artist ?? {}) as Record<string, unknown>;
  return {
    id: song.id,
    name: text(song.name),
    artist: text(artist.name),
    artworkUrl: text(song.thumbnail_url) || text(artist.thumbnail_url) || null,
    youtubeUrl: youtubeVideoUrl(song.youtube_url),
  };
};

/** The song the Worker put in the page, if it is the song `id`. */
export const songFromPageData = (json: string | null | undefined, id: number): SharedSong | null => {
  if (!json) return null;
  try {
    const song = songFromResponse({ data: { songs_by_pk: JSON.parse(json) } });
    return song?.id === id ? song : null;
  } catch {
    return null;
  }
};

/** The page data the Worker writes, safe inside a <script> element. */
export const songPageData = (song: SharedSong) =>
  JSON.stringify({
    id: song.id,
    name: song.name,
    thumbnail_url: song.artworkUrl,
    artist: { name: song.artist, thumbnail_url: null },
    youtube_url: song.youtubeUrl,
  }).replace(/</g, "\\u003c");

export const SONG_DATA_ELEMENT_ID = "rc-shared-song";
