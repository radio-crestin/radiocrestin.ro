// What the site reports to PostHog. The built file carries this file's name, and the player can't start without it:
// a name an ad blocker may match ("posthog", "analytics", "tracking") could stop the radio, not just the reports.

import type { PostHog } from "posthog-js";
import {
  changedPersonProperties,
  isFirstOpenThisVisit,
  rememberSentPersonProperties,
  sentPersonProperties,
} from "@/utils/analyticsHistory";
import { recordOnlySampledSessions } from "@/utils/replaySampling";
import { classifyTrafficSource, type TrafficSource } from "@/utils/trafficSource";
import type { AnnouncementEventType, ClickTarget, Placement } from "@/models/Announcement";

const POSTHOG_KEY = "phc_9lTquHDSyoFxkYq4VPd8cFiQ21VZd627Lv8jSV8S7Fi";

// posthog-js (~130KB gzipped) is dynamically imported on idle so it stays out
// of the islands' hydration bundles. Events fired before it arrives are queued
// and flushed in order once init completes.
let client: PostHog | null = null;
let loadFailed = false;
let initialized = false;
const pending: Array<(ph: PostHog) => void> = [];

const withPostHog = (fn: (ph: PostHog) => void) => {
  if (client) fn(client);
  else if (!loadFailed) pending.push(fn);
};

export const initPostHog = () => {
  if (typeof window === "undefined" || initialized) return;
  initialized = true;

  // Classified at entry, before PostHog loads: a station click in the
  // meantime pushState()s away the landing query string
  const traffic = classifyTrafficSource(
    document.referrer,
    new URLSearchParams(window.location.search),
    window.location.hostname,
  );

  const load = () => {
    import("posthog-js")
      // Set up in a task of its own: running the library already takes ~80ms at 6× CPU
      .then((module) => new Promise<typeof module>((resolve) => setTimeout(resolve, 0, module)))
      .then(({ default: posthog }) => {
        posthog.init(POSTHOG_KEY, {
          api_host: "https://k.radiocrestin.ro",
          ui_host: "https://eu.posthog.com",
          defaults: "2026-01-30",
          person_profiles: "identified_only",
          // Off: 85% of its events repeated ours (play, a station opened, previous / next), a seventh of the
          // project's monthly events, and it runs in every click (6–12 ms at 4× CPU). An action worth knowing
          // gets its own event below. Rage clicks go with it.
          autocapture: false,
          capture_pageview: true,
          capture_pageleave: true,
          persistence: "localStorage+cookie",
          session_idle_timeout_seconds: 14400, // 4 hours — keeps session alive during passive listening
          disable_surveys: true, // surveys unused — stops the 32KB surveys.js bundle from loading
          disable_session_recording: true, // recordOnlySampledSessions decides, below
          // Overrides the project's canvas capture. The only canvas is the
          // decorative hero wash (Header StationWash, 1400×680): rrweb
          // WebP-encodes it with a synchronous toDataURL whenever it's
          // inserted — inside the station-click task, ~650ms of an ~860ms
          // click at 4× CPU — and again on every 5-min full snapshot, for
          // every recorded visitor.
          session_recording: {
            captureCanvas: { recordCanvas: false },
          },
          loaded: (ph) => {
            // Session-scoped so every event this visit carries the entry
            // channel, while the next visit re-attributes from scratch.
            // "internal" (own-domain referrer, e.g. station page → homepage)
            // keeps whatever the session already registered.
            if (traffic.source !== "internal") {
              ph.register_for_session({
                traffic_source: traffic.source,
                ...(traffic.detail && { traffic_source_detail: traffic.detail }),
              });
            }
          },
        });
        recordOnlySampledSessions(posthog);

        // Identify with the app's persistent user ID
        posthog.identify(getUserId());
        syncPersonSnapshot(posthog, traffic);

        client = posthog;
        pending.forEach((fn) => fn(posthog));
        pending.length = 0;
      })
      .catch(() => {
        // Chunk unreachable (offline, stale deploy) — analytics off for this page view
        loadFailed = true;
        pending.length = 0;
      });
  };

  afterFirstPaint(() => {
    // requestIdleCallback is unavailable on Safari/iOS — a large share of listeners
    if ("requestIdleCallback" in window) {
      requestIdleCallback(load, { timeout: 4000 });
    } else {
      setTimeout(load, 1500);
    }
  });
};

// Runs `fn` once the first contentful paint is on screen. Hydration often ends
// before the first frame is presented, and an idle callback alone can then
// start the ~130KB posthog-js download ahead of it, competing with the page's
// own first-render bytes. Falls back to running right away where paint timing
// is unsupported, and after 3s where no paint comes (background tabs).
const afterFirstPaint = (fn: () => void) => {
  let done = false;
  const run = () => {
    if (done) return;
    done = true;
    fn();
  };
  if (
    typeof PerformanceObserver === "undefined" ||
    !PerformanceObserver.supportedEntryTypes?.includes("paint")
  ) {
    run();
    return;
  }
  const observer = new PerformanceObserver((list) => {
    if (list.getEntriesByName("first-contentful-paint").length === 0) return;
    observer.disconnect();
    run();
  });
  observer.observe({ type: "paint", buffered: true });
  setTimeout(() => {
    observer.disconnect();
    run();
  }, 3000);
};

const USER_ID_KEY = "radio_crestin_user_id";

export const getUserId = (): string => {
  if (typeof window === "undefined") return "";
  let userId = localStorage.getItem(USER_ID_KEY);
  if (!userId) {
    userId = `user_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`;
    localStorage.setItem(USER_ID_KEY, userId);
  }
  return userId;
};

const SORT_PREFERENCE_KEY = "station-sort-preference";
const FAVOURITES_STORE_KEY = "favourites-store"; // zustand persist key (useFavourite)

const readFavoriteSlugs = (): string[] => {
  try {
    const raw = localStorage.getItem(FAVOURITES_STORE_KEY);
    if (!raw) return [];
    const items = JSON.parse(raw)?.state?.favouriteItems;
    return Array.isArray(items) ? items : [];
  } catch {
    return [];
  }
};

// Snapshot long-lived preferences onto the person profile so "what favourites
// / sort do users have" is answerable even for users who never touch those
// controls again. Later changes keep the properties fresh via $set
// piggybacked on favorite_toggled / sort_changed.
//
// Only what changed since this browser last sent it goes out: the same
// values used to go out again on every visit, a `$set` event each time.
const syncPersonSnapshot = (ph: PostHog, traffic: TrafficSource) => {
  const favorites = readFavoriteSlugs();
  const isEntry = traffic.source !== "internal";
  const sent = sentPersonProperties();
  const changed = changedPersonProperties(sent, {
    favorite_stations: favorites,
    favorite_count: favorites.length,
    station_sort: localStorage.getItem(SORT_PREFERENCE_KEY) || "recommended",
    // Last-touch channel, GA-style "last non-direct": a plain direct visit
    // never overwrites a known acquisition source
    ...(isEntry && traffic.source !== "direct" && { last_traffic_source: traffic.source }),
  });
  // First-touch — $set_once writes only if the person doesn't have it yet,
  // so once from this browser is enough
  const firstTouch =
    isEntry && sent?.initial_traffic_source === undefined
      ? { initial_traffic_source: traffic.source }
      : undefined;
  if (!changed && !firstTouch) return;
  ph.setPersonProperties(changed ?? undefined, firstTouch);
  rememberSentPersonProperties({ ...changed, ...firstTouch });
};

const serializeError = (error: unknown): string => {
  if (error instanceof Error) return error.message;
  if (typeof error === "string") return error;
  try {
    const json = JSON.stringify(error);
    return json === "{}" ? `[${typeof error}] (empty object)` : json;
  } catch {
    return String(error);
  }
};

export const captureException = (error: unknown, context?: string) => {
  const original = error instanceof Error ? error : new Error(serializeError(error));
  const message = context ? `${context}: ${original.message}` : original.message;

  // Create a new Error at this call site so PostHog gets a useful stack trace.
  // The original error (e.g. TypeError from fetch) often has an empty/browser-internal stack.
  const err = new Error(message, { cause: original });
  err.name = original.name;
  // Keep the NEW error's stack (points to our code) — don't overwrite with the original's
  withPostHog((ph) => ph.captureException(err));
};

/**
 * A station shown in the player: picked, stepped to with previous / next, or its page loaded.
 *
 * Reported once per station per visit: 40% of these events were a station the same visit had opened before
 * (a reload, another page, back and forth between two stations).
 */
export const trackStationOpened = (stationSlug: string, stationName: string, stationId?: number) => {
  withPostHog((ph) => {
    if (!isFirstOpenThisVisit(ph.get_session_id(), stationSlug)) return;
    ph.capture("station_opened", {
      station_slug: stationSlug,
      station_name: stationName,
      ...(stationId != null && { station_id: stationId }),
    });
  });
};

export const trackFavoriteToggled = (
  stationSlug: string,
  isFavorite: boolean,
  stationId?: number,
  allFavorites?: string[],
) => {
  // Keep the person profile's favourites list current so "which stations
  // do users favourite most" can be answered from person properties
  const favorites = allFavorites && {
    favorite_stations: allFavorites,
    favorite_count: allFavorites.length,
  };
  withPostHog((ph) => {
    ph.capture("favorite_toggled", {
      station_slug: stationSlug,
      is_favorite: isFavorite,
      ...(stationId != null && { station_id: stationId }),
      ...(favorites && { $set: favorites }),
    });
    if (favorites) rememberSentPersonProperties(favorites);
  });
};

/** @deprecated Use trackFavoriteToggled */
export const trackFavouriteToggled = trackFavoriteToggled;

export const trackListeningStarted = (stationSlug: string, stationName: string, stationId?: number) => {
  withPostHog((ph) => ph.capture("listening_started", {
    station_slug: stationSlug,
    station_name: stationName,
    ...(stationId != null && { station_id: stationId }),
  }));
};

/** @deprecated Use trackListeningStarted */
export const trackListeningStart = trackListeningStarted;

export const trackListeningStopped = (
  stationSlug: string,
  stationName: string,
  durationSeconds: number,
  reason: string = "stop",
  stationId?: number,
  stoppedBy?: string,
) => {
  withPostHog((ph) => ph.capture("listening_stopped", {
    station_slug: stationSlug,
    station_name: stationName,
    duration_seconds: Math.round(durationSeconds),
    reason,
    ...(stoppedBy && { stopped_by: stoppedBy }),
    ...(stationId != null && { station_id: stationId }),
  }));
};

/** @deprecated Use trackListeningStopped */
export const trackListeningStop = trackListeningStopped;

export const trackListeningStoppedBeacon = (
  stationSlug: string,
  stationName: string,
  durationSeconds: number,
  reason: string = "tab_closed",
  stationId?: number,
) => {
  withPostHog((ph) => ph.capture("listening_stopped", {
    station_slug: stationSlug,
    station_name: stationName,
    duration_seconds: Math.round(durationSeconds),
    reason,
    ...(stationId != null && { station_id: stationId }),
  }, { transport: "sendBeacon" }));
};


export type ShareChannel = "whatsapp" | "facebook" | "telegram" | "copy_link" | "native";
export type ShareSource = "hero" | "player_menu";

export const trackShareCompleted = (
  stationSlug: string,
  stationName: string,
  channel: ShareChannel,
  source: ShareSource,
  stationId?: number,
) => {
  withPostHog((ph) => ph.capture("share_completed", {
    station_slug: stationSlug,
    station_name: stationName,
    channel,
    source,
    ...(stationId != null && { station_id: stationId }),
  }));
};

export const trackSearchPerformed = (
  query: string,
  resultsCount: number,
  source: "typed" | "url" = "typed",
) => {
  withPostHog((ph) => ph.capture("search_performed", {
    query,
    results_count: resultsCount,
    has_results: resultsCount > 0,
    source,
  }));
};

export const trackStationUnreachable = (
  stationSlug: string,
  stationName: string,
  streamType?: string | null,
  stationId?: number,
) => {
  withPostHog((ph) => ph.capture("station_unreachable", {
    station_slug: stationSlug,
    station_name: stationName,
    ...(streamType && { stream_type: streamType }),
    ...(stationId != null && { station_id: stationId }),
  }));
};

export const trackSortChanged = (sortBy: string) => {
  withPostHog((ph) => {
    ph.capture("sort_changed", {
      sort_by: sortBy,
      // Mirror onto the person profile — answers "what sort do users have"
      $set: { station_sort: sortBy },
    });
    rememberSentPersonProperties({ station_sort: sortBy });
  });
};

export const trackReviewSubmitted = (
  stationSlug: string,
  stationName: string,
  stars: number,
  stationId?: number,
  songId?: number,
) => {
  withPostHog((ph) => ph.capture("review_submitted", {
    station_slug: stationSlug,
    station_name: stationName,
    stars,
    ...(stationId != null && { station_id: stationId }),
    ...(songId != null && { song_id: songId }),
  }));
};

export type FormTrackedEvent = "form_opened" | "form_step" | "form_submitted" | "form_closed";

export const trackForm = (
  event: FormTrackedEvent,
  properties: { form_slug: string; announcement_slug: string; step?: number },
) => {
  withPostHog((ph) => ph.capture(event, properties));
};

export interface AnnouncementEventProperties {
  announcement_slug: string;
  announcement_category: string | null;
  action_type: string | null;
  position: number;
  platform: "web";
  target: ClickTarget | null;
  placement: Placement;
  station_slug: string | null;
  video_provider?: string;
  video_kind?: string;
  link_url?: string;
}

/** Captures announcement_impression, announcement_clicked, … (names from the announcements SPEC). */
export const trackAnnouncement = (
  type: AnnouncementEventType,
  properties: AnnouncementEventProperties,
) => {
  withPostHog((ph) => ph.capture(`announcement_${type}`, properties));
};

export const trackContactSubmitted = (kind: string, source: string) => {
  withPostHog((ph) => ph.capture("contact_submitted", { kind, source }));
};

export type SharedSongAction = "shown" | "play_station" | "open_app" | "youtube" | "dismissed";

/** A song shared from the apps (`/<slug>/melodie/<id>/`): seen, and what the visitor did with it. */
export const trackSharedSong = (action: SharedSongAction, songId: number, stationSlug: string) => {
  withPostHog((ph) => ph.capture("shared_song", { action, song_id: songId, station_slug: stationSlug }));
};
