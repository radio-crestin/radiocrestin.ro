import { trackListeningStarted, trackListeningStopped, trackListeningStoppedBeacon } from "@/utils/posthog";

/**
 * The shortest stretch of listening that is reported, as in the mobile app.
 *
 * Shorter ones were 22% of the listening events and 0.03% of the hours: a tap on the way to another station, or a
 * pause right after a play.
 */
export const MIN_REPORTED_LISTEN_MS = 10_000;

export interface ListenedStation {
  slug: string;
  title: string;
  id: number;
}

export type ListeningEnd = "stop" | "station_switch" | "tab_closed";

export interface ListeningSession {
  readonly station: ListenedStation;
  /** Reports the stretch as `listening_stopped`, unless it was shorter than MIN_REPORTED_LISTEN_MS. */
  end(reason: ListeningEnd): void;
  /** Another play took its place: nothing more is reported for it. */
  abandon(): void;
}

/**
 * Starts timing a stretch of listening to `station`. Its `listening_started` goes out once it has lasted
 * MIN_REPORTED_LISTEN_MS, so stepping through the stations reports nothing.
 */
export const startListeningSession = (station: ListenedStation): ListeningSession => {
  const startedAt = Date.now();
  let startReported = false;
  let over = false;

  const reportStart = () => {
    if (startReported) return;
    startReported = true;
    trackListeningStarted(station.slug, station.title, station.id);
  };
  const startTimer = setTimeout(reportStart, MIN_REPORTED_LISTEN_MS);

  const finish = () => {
    over = true;
    clearTimeout(startTimer);
  };

  return {
    station,
    end(reason) {
      if (over) return;
      finish();
      const listenedMs = Date.now() - startedAt;
      if (listenedMs < MIN_REPORTED_LISTEN_MS) return;
      // The timer can run late (a tab asleep in the background), and every stop has its start
      reportStart();
      // A closing tab only gets a beacon out
      const report = reason === "tab_closed" ? trackListeningStoppedBeacon : trackListeningStopped;
      report(station.slug, station.title, listenedMs / 1000, reason, station.id);
    },
    abandon() {
      if (!over) finish();
    },
  };
};
