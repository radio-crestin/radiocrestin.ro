import { CONSTANTS } from "@/constants/constants";
import type { IReview, IStation, IStationGroup } from "@/models/Station";
import { captureException } from "@/utils/events";
import {
  API_BASE,
  isTransient,
  isTransientHttpStatus,
  parseJsonOrThrowTransient,
  timeoutSignal,
} from "@/services/http";
import {
  maintenanceFromBody,
  maintenanceFromResponse,
  reportMaintenance,
  type IMaintenance,
} from "@/services/maintenance";

export { isTransientHttpStatus };

const getTimestamp = () => Math.floor(Date.now() / 10000) * 10;

export type IStationMetadata = Partial<IStation> & { id: number };

/** A station shows on the website when its `platforms` include "web"; without the field (an older API or
 * the fallback data) it shows. */
export const isShownOnWeb = (station: Pick<IStation, "platforms">) =>
  !Array.isArray(station.platforms) || station.platforms.includes("web");

const isClient = () => typeof window !== "undefined";

// The backup dataset is for builds while the API is unreachable. A page always
// ships with its stations, newer than the backup, so in the browser a failed
// request brings none: the page keeps what it shows and asks again, instead
// of first downloading ~120KB on a connection that just failed. Imported on
// demand to stay out of the client bundle.
const getFallbackStations = async () => {
  if (isClient()) return { stations: [] as IStation[], station_groups: [] as IStationGroup[] };
  try {
    const { default: fallbackData } = await import(
      "@/data/fallback-stations.json"
    );
    return {
      stations: (fallbackData?.data?.stations || []) as unknown as IStation[],
      station_groups: (fallbackData?.data?.station_groups || []) as unknown as IStationGroup[],
    };
  } catch {
    return { stations: [] as IStation[], station_groups: [] as IStationGroup[] };
  }
};

/** The maintenance an answer announces, reported to the listeners; null for any other answer. */
const reported = (info: IMaintenance | null) => {
  if (info) reportMaintenance(info);
  return info;
};

const responseMaintenance = async (response: Response) =>
  reported(await maintenanceFromResponse(response));

const bodyMaintenance = (data: unknown) => reported(maintenanceFromBody(data));

export interface IStationsResult {
  stations: IStation[];
  station_groups: IStationGroup[];
  /** True when the API answered with its stations; false for the bundled fallback (a build) or none (the browser). */
  fromApi: boolean;
  /** Set when the API is in maintenance; the stations are then as for a failure. */
  maintenance: IMaintenance | null;
}

const fallbackResult = async (maintenance: IMaintenance | null = null): Promise<IStationsResult> => ({
  ...(await getFallbackStations()),
  fromApi: false,
  maintenance,
});

// Below the 10 s poll, so a hung request never holds up the next one, yet
// enough for a slow connection.
const CLIENT_TIMEOUT_MS = 9000;

export const getStations = async (): Promise<IStationsResult> => {
  const endpoint = `${CONSTANTS.API_ENDPOINT}?timestamp=${getTimestamp()}`;
  try {
    const response = await fetch(endpoint, {
      method: "GET",
      headers: {
        accept: "*/*",
      },
      signal: timeoutSignal(isClient() ? CLIENT_TIMEOUT_MS : 2000),
    });

    if (!response.ok) {
      const maintenance = await responseMaintenance(response);
      if (maintenance || isTransientHttpStatus(response.status)) {
        return fallbackResult(maintenance);
      }
      const body = await response.text().catch(() => "(unreadable)");
      throw new Error(`HTTP ${response.status} from ${endpoint}: ${body}`);
    }

    const data = await parseJsonOrThrowTransient(response);
    const maintenance = bodyMaintenance(data);
    if (maintenance) return fallbackResult(maintenance);

    const stations = (data?.data?.stations || []).filter(isShownOnWeb);
    if (stations.length === 0) {
      return fallbackResult();
    }

    return {
      stations,
      station_groups: data?.data?.station_groups || [],
      fromApi: true,
      maintenance: null,
    };
  } catch (error) {
    if (!isTransient(error)) {
      captureException(error, `getStations failed [${endpoint}]`);
    }
    return fallbackResult();
  }
};

/**
 * The stations' live metadata; with `changesFromTimestamp`, only of those that
 * changed since. Null when the request failed: unlike [] (nothing changed),
 * the caller has to ask again for the same changes.
 */
export const getStationsMetadata = async (
  changesFromTimestamp?: number,
  explicitTimestamp?: number,
): Promise<IStationMetadata[] | null> => {
  const ts = explicitTimestamp ?? getTimestamp();
  let endpoint = `${API_BASE}/stations-metadata?timestamp=${ts}`;
  if (changesFromTimestamp) {
    endpoint += `&changes_from_timestamp=${changesFromTimestamp}`;
  }
  try {
    const response = await fetch(endpoint, {
      method: "GET",
      headers: {
        accept: "*/*",
      },
      signal: timeoutSignal(CLIENT_TIMEOUT_MS),
    });

    if (!response.ok) {
      if (await responseMaintenance(response)) return null;
      // 400 usually means client clock is skewed — skip silently
      if (response.status === 400) return null;
      if (isTransientHttpStatus(response.status)) return null;
      const body = await response.text().catch(() => "(unreadable)");
      throw new Error(`HTTP ${response.status} from ${endpoint}: ${body}`);
    }

    const data = await parseJsonOrThrowTransient(response);
    if (bodyMaintenance(data)) return null;
    return data?.data?.stations_metadata ?? null;
  } catch (error) {
    if (!isTransient(error)) {
      captureException(error, `getStationsMetadata failed [${endpoint}]`);
    }
    return null;
  }
};

export interface ISongHistoryItem {
  timestamp: string;
  listeners: number | null;
  song: {
    id: number;
    name: string;
    thumbnail_url: string | null;
    /** The song's own YouTube video; absent or null when the API knows none. */
    youtube_url?: string | null;
    artist: {
      id: number;
      name: string;
      thumbnail_url: string | null;
    } | null;
  } | null;
}

export interface ISongHistoryResponse {
  station_id: number;
  station_slug: string;
  station_title: string;
  from_timestamp: number;
  to_timestamp: number;
  count: number;
  history: ISongHistoryItem[];
}

/** A window of a station's song history; null when the request failed. */
export const getStationSongHistory = async (
  stationSlug: string,
  fromTimestamp?: number,
  toTimestamp?: number,
): Promise<ISongHistoryResponse | null> => {
  let endpoint = `${API_BASE}/stations-metadata-history?station_slug=${encodeURIComponent(stationSlug)}`;
  if (fromTimestamp) {
    endpoint += `&from_timestamp=${fromTimestamp}`;
  }
  if (toTimestamp) {
    endpoint += `&to_timestamp=${toTimestamp}`;
  }
  try {
    const response = await fetch(endpoint, {
      method: "GET",
      headers: { accept: "*/*" },
      signal: timeoutSignal(CLIENT_TIMEOUT_MS),
    });

    if (!response.ok) {
      if (await responseMaintenance(response)) return null;
      if (isTransientHttpStatus(response.status)) return null;
      const body = await response.text().catch(() => "(unreadable)");
      throw new Error(`HTTP ${response.status} from ${endpoint}: ${body}`);
    }

    const data = await parseJsonOrThrowTransient(response);
    if (bodyMaintenance(data)) return null;
    return data?.data?.stations_metadata_history || null;
  } catch (error) {
    if (!isTransient(error)) {
      captureException(error, `getStationSongHistory failed [${stationSlug}]`);
    }
    return null;
  }
};

const HISTORY_RETRY_DELAYS_MS = [1000, 3000];

/**
 * getStationSongHistory for a visitor waiting to see it: a failed request is
 * asked again twice before the null. `isCurrent` ends that early when nobody
 * waits for the answer anymore.
 */
export const getStationSongHistoryWithRetry = async (
  stationSlug: string,
  fromTimestamp?: number,
  toTimestamp?: number,
  isCurrent: () => boolean = () => true,
): Promise<ISongHistoryResponse | null> => {
  for (const delay of HISTORY_RETRY_DELAYS_MS) {
    const page = await getStationSongHistory(stationSlug, fromTimestamp, toTimestamp);
    if (page || !isCurrent()) return page;
    await new Promise((resolve) => setTimeout(resolve, delay));
    if (!isCurrent()) return null;
  }
  return getStationSongHistory(stationSlug, fromTimestamp, toTimestamp);
};

export const getStationReviews = async (
  stationId: number,
): Promise<IReview[]> => {
  // Station ids start at 0 (aripi-spre-cer IS station 0), so only negative /
  // NaN ids are invalid and skip the request.
  if (!Number.isFinite(stationId) || stationId < 0) return [];
  const endpoint = `${API_BASE}/reviews?station_id=${stationId}&timestamp=${getTimestamp()}`;
  try {
    const response = await fetch(endpoint, {
      method: "GET",
      headers: {
        accept: "*/*",
      },
      signal: timeoutSignal(10000), // the only way to the reviews after the page's first 24: slow links too
    });

    if (!response.ok) {
      if (await responseMaintenance(response)) return [];
      if (isTransientHttpStatus(response.status)) return [];
      const body = await response.text().catch(() => "(unreadable)");
      throw new Error(`HTTP ${response.status} from ${endpoint}: ${body}`);
    }

    const data = await parseJsonOrThrowTransient(response);
    if (bodyMaintenance(data)) return [];
    return data?.data?.reviews || [];
  } catch (error) {
    if (!isTransient(error)) {
      captureException(error, `getStationReviews failed [stationId=${stationId}]`);
    }
    return [];
  }
};
