// Which of a station's streams the player plays, and what it does when the
// HLS stream fails. Pure, so the decisions are tested without a browser; the
// player (components/RadioPlayer) carries them out.

import { maintenanceFromText } from "@/services/maintenance";

export enum STREAM_TYPE {
  HLS = "HLS",
  PROXY = "proxied_stream",
  ORIGINAL = "direct_stream",
}

/** Best first: our HLS origin, then the proxy, then the station's own server. */
export const STREAM_ORDER: readonly STREAM_TYPE[] = [STREAM_TYPE.HLS, STREAM_TYPE.PROXY, STREAM_TYPE.ORIGINAL];

/**
 * The stream types to try, best first. `skipHls` (the API is in maintenance,
 * and the HLS origin with it) leaves HLS out, unless it is the station's only stream.
 */
const candidates = (available: readonly string[], skipHls: boolean): STREAM_TYPE[] => {
  const present = STREAM_ORDER.filter((type) => available.includes(type));
  const withoutHls = present.filter((type) => type !== STREAM_TYPE.HLS);
  return skipHls && withoutHls.length > 0 ? withoutHls : present;
};

/** The stream a station starts with; null when it has none the player knows. */
export const firstStreamType = (available: readonly string[], skipHls = false): STREAM_TYPE | null =>
  candidates(available, skipHls)[0] ?? null;

/**
 * The stream to try after `current` failed: the next one, wrapping around, or
 * `current` again when it is the only one. Null when the station has none.
 */
export const nextStreamType = (
  available: readonly string[],
  current: STREAM_TYPE | null,
  skipHls = false,
): STREAM_TYPE | null => {
  const list = candidates(available, skipHls);
  if (list.length === 0) return null;
  const index = current ? list.indexOf(current) : -1;
  return list[(index + 1) % list.length];
};

/** The stream picked for a station, and what may since have made it the wrong one to play. */
export interface PickedStream {
  type: STREAM_TYPE;
  /** Whether the API was in maintenance when it was picked. */
  maintenance: boolean;
  /** The player ran out of retries on it and stopped. */
  gaveUp?: boolean;
}

/**
 * The stream a play starts with: the picked one, or the best one again when
 * maintenance began or ended since, or when the player gave up. Giving up
 * leaves the last stream that failed as the picked one.
 */
export const streamTypeToPlay = (
  available: readonly string[],
  picked: PickedStream | null,
  maintenance: boolean,
): STREAM_TYPE | null =>
  picked && !picked.gaveUp && picked.maintenance === maintenance
    ? picked.type
    : firstStreamType(available, maintenance);

/** Times the player tries a station before it gives up. */
export const MAX_TRIES = 20;

/** The shortest time between the starts of two tries (ms): all of them fit in 5 s when the servers refuse at once. */
export const TRY_INTERVAL_MS = 240;

/**
 * How long to wait before the next try (ms), given how long ago the failed one
 * started. A server that refuses at once is asked again a little later; after
 * a try that took longer, or a stream that played, the next one starts at once.
 */
export const waitBeforeNextTry = (sinceTryStarted: number): number =>
  Math.max(0, TRY_INTERVAL_MS - sinceTryStarted);

/**
 * Seconds of sound after which a stream counts as working again and the
 * player gets all its retries back. Sound alone is not enough: a stream that
 * drops after a second or two would then be retried forever.
 */
export const RETRY_REFILL_SOUND_S = 15;

/** How much sound was heard since the last failure. */
export interface SoundMeter {
  /** The playhead is at `position` (s) at `now` (ms); returns the seconds of sound so far. */
  move(position: number, now: number): number;
  /** The stream failed: count from zero. */
  restart(): void;
}

/**
 * Counts from the playhead's moves, never more than the time that passed:
 * a jump (hls.js seeking to its start position or the live edge) is not sound,
 * and neither is a stalled stream, whose playhead stands still.
 */
export const createSoundMeter = (): SoundMeter => {
  let last: { position: number; now: number } | null = null;
  let heard = 0;
  return {
    move(position, now) {
      if (last) heard += Math.max(0, Math.min(position - last.position, (now - last.now) / 1000));
      last = { position, now };
      return heard;
    },
    restart() {
      last = null;
      heard = 0;
    },
  };
};

// hls.js's ErrorTypes / ErrorDetails values (hls.js itself loads on demand,
// so it is not imported here; the tests check these against it).
export const HLS_ERROR = {
  NETWORK: "networkError",
  MEDIA: "mediaError",
  MANIFEST_LOAD_ERROR: "manifestLoadError",
  MANIFEST_LOAD_TIMEOUT: "manifestLoadTimeOut",
  MANIFEST_PARSING_ERROR: "manifestParsingError",
  FRAG_PARSING_ERROR: "fragParsingError",
} as const;

const MANIFEST_ERRORS: ReadonlySet<string> = new Set([
  HLS_ERROR.MANIFEST_LOAD_ERROR,
  HLS_ERROR.MANIFEST_LOAD_TIMEOUT,
  HLS_ERROR.MANIFEST_PARSING_ERROR,
]);

/** Media errors and network errors each get this many in-place recoveries. */
export const HLS_MAX_RECOVERIES = 3;

// Buffered audio above which an in-place network recovery is free (doesn't
// spend a recovery): more than one hls.js retry cycle (~18s), so the
// listener hears nothing while it runs.
export const HLS_FREE_RECOVERY_BUFFER_S = 20;

export interface HlsErrorFacts {
  /** hls.js's `data.type`, `data.details` and `data.fatal`. */
  type: string;
  details: string;
  fatal: boolean;
  /** The failed request's HTTP status (`data.response?.code`). */
  httpStatus?: number;
  /** Whether this hls.js instance has parsed its playlist yet. */
  manifestParsed: boolean;
  /** The playlist loaded is the 2-minute start variant (index-2m.m3u8). */
  startVariant: boolean;
  /** The failed answer's body is the maintenance JSON. */
  maintenance: boolean;
  /** In-place recoveries already spent on this stream. */
  recoveries: number;
  /** Seconds of audio buffered ahead of the playhead. */
  bufferedAhead: number;
}

export type HlsErrorAction =
  /** Nothing to do: hls.js handles it, or it is not worth acting on. */
  | "ignore"
  /** Give up on HLS for now: play the station's next stream type. */
  | "next-stream"
  /** The origin lacks this station's start variant: load index.m3u8 instead. */
  | "load-live-playlist"
  /** hls.recoverMediaError(): a MediaSource reset. */
  | "recover-media"
  /** hls.startLoad(-1): reload from the live edge. */
  | "recover-network";

/** What the player does about one hls.js ERROR event. */
export const hlsErrorAction = (error: HlsErrorFacts): HlsErrorAction => {
  const isNetwork = error.type === HLS_ERROR.NETWORK;
  const missingStartVariant =
    error.details === HLS_ERROR.MANIFEST_LOAD_ERROR && error.httpStatus === 404 && error.startVariant;

  // The origin answers that it is in maintenance: nothing on it loads until
  // it ends, fatal or not, so don't wait for retries or the stuck timer.
  if (isNetwork && error.maintenance) return "next-stream";
  if (!error.fatal) return "ignore";

  // The playlist never loaded: startLoad() cannot request it again, so an
  // in-place retry would only wait for the stuck timer. Go straight to the
  // next stream, except for an origin that has the station but not its
  // 2-minute start variant.
  if (!error.manifestParsed && MANIFEST_ERRORS.has(error.details)) {
    return missingStartVariant ? "load-live-playlist" : "next-stream";
  }

  if (error.type === HLS_ERROR.MEDIA) {
    // Corrupt segment: recoverMediaError() would re-download the same bad bytes
    if (error.details === HLS_ERROR.FRAG_PARSING_ERROR) return "next-stream";
    // Other media errors (buffer issues): a MediaSource reset helps
    return error.recoveries < HLS_MAX_RECOVERIES ? "recover-media" : "next-stream";
  }

  if (isNetwork) {
    if (missingStartVariant) return "load-live-playlist";
    // Permanent HTTP errors: an in-place retry cannot help
    if (error.httpStatus === 403 || error.httpStatus === 410) return "next-stream";
    // Transient errors (400, 404, timeouts, network hiccups) during playback.
    // 400/404 often happen during transcoder restarts, when a new playlist
    // names segments that don't exist yet: restarting from the live edge
    // helps. Retries while plenty is buffered are free, or spaced-out origin
    // hangs would add up to a needless switch to the MP3 stream.
    if (error.bufferedAhead > HLS_FREE_RECOVERY_BUFFER_S || error.recoveries < HLS_MAX_RECOVERIES) {
      return "recover-network";
    }
  }

  // Recovery exhausted or unknown error: the next stream type
  return "next-stream";
};

/** hls.js's `networkDetails` for a failed request (the XMLHttpRequest) carries the maintenance JSON. */
export const hlsAnswerIsMaintenance = (networkDetails: unknown): boolean => {
  if (!networkDetails || typeof networkDetails !== "object") return false;
  const xhr = networkDetails as { responseType?: string; responseText?: string; response?: unknown };
  try {
    if (xhr.responseType === "" || xhr.responseType === "text") {
      return maintenanceFromText(xhr.responseText) !== null;
    }
    // Segments load as an ArrayBuffer; the maintenance JSON is under 1 KB
    if (xhr.response instanceof ArrayBuffer && xhr.response.byteLength < 16_384) {
      return maintenanceFromText(new TextDecoder().decode(xhr.response)) !== null;
    }
  } catch {
    // A body the browser won't hand over (or a fetch Response): not known to be maintenance
  }
  return false;
};
