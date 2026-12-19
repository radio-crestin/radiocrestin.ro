// A station whose stream is plain http:// can't play inside the https site
// (mixed content): the player opens it in a small window instead. Browsers
// allow that window only during a click or key press, so it is opened right
// in the handler that starts the station, and never silently given up on:
// when a browser blocks it, the player shows a button that opens it.

import { firstStreamType, STREAM_TYPE } from "@/utils/playerStreams";
import { getUserId } from "@/utils/posthog";

interface StationWithStreams {
  slug: string;
  station_streams?: { type: string; stream_url: string }[];
}

/** The stream's URL with the listening-session parameters the player adds. */
export const streamUrlWithSession = (streamUrl: string): string => {
  const url = new URL(streamUrl);
  if (typeof window !== "undefined") {
    url.searchParams.set("ref", window.location.hostname);
    url.searchParams.set("s", getUserId());
  }
  return url.toString();
};

/** A plain-http stream on the https site: it can only play in its own window. */
export const needsOwnWindow = (streamUrl: string, pageProtocol: string): boolean =>
  pageProtocol === "https:" && streamUrl.startsWith("http://");

const POPUP_WIDTH = 420;
const POPUP_HEIGHT = 180;
// One click can reach the window twice (its handler, then the player's
// effect): within this long after it opened, the second leaves it alone. A
// blocked attempt is never reused: the next click tries again.
const SAME_OPEN_MS = 4000;

const openedAt = new Map<string, number>();

/** Opens the station's stream window; false when the browser blocked it. */
export const openStreamWindow = (slug: string, streamUrl: string): boolean => {
  const left = Math.round((screen.width - POPUP_WIDTH) / 2);
  const top = Math.round(screen.availHeight - POPUP_HEIGHT - 60);
  const opened = !!window.open(
    streamUrl,
    `http-player-${slug}`,
    `width=${POPUP_WIDTH},height=${POPUP_HEIGHT},left=${left},top=${top},menubar=no,toolbar=no,status=no,resizable=yes`,
  );
  if (opened) openedAt.set(slug, Date.now());
  return opened;
};

/** Whether this station's window opened moments ago (by the same click). */
export const openedJustNow = (slug: string): boolean =>
  Date.now() - (openedAt.get(slug) ?? 0) < SAME_OPEN_MS;

/** The http:// stream a station would start with now, if it needs its own window. */
export const ownWindowStreamUrl = (
  station: StationWithStreams,
  type: STREAM_TYPE | null,
  pageProtocol: string,
): string | null => {
  if (!type || type === STREAM_TYPE.HLS) return null;
  const stream = station.station_streams?.find((s) => s.type === type);
  if (!stream?.stream_url || !needsOwnWindow(stream.stream_url, pageProtocol)) return null;
  return streamUrlWithSession(stream.stream_url);
};

/**
 * Call from the click that picks a station: when it will start on a
 * plain-http stream (no HLS, or HLS skipped in maintenance), its window opens
 * now, inside the gesture.
 */
export const openStationWindowInGesture = (station: StationWithStreams, inMaintenance: boolean) => {
  if (typeof window === "undefined") return;
  const types = (station.station_streams ?? []).map((s) => s.type);
  const url = ownWindowStreamUrl(station, firstStreamType(types, inMaintenance), window.location.protocol);
  if (url) openStreamWindow(station.slug, url);
};
