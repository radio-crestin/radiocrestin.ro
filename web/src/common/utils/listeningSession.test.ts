import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { started, stopped, stoppedBeacon } = vi.hoisted(() => ({
  started: vi.fn(),
  stopped: vi.fn(),
  stoppedBeacon: vi.fn(),
}));
vi.mock("@/utils/posthog", () => ({
  trackListeningStarted: started,
  trackListeningStopped: stopped,
  trackListeningStoppedBeacon: stoppedBeacon,
}));

import { MIN_REPORTED_LISTEN_MS, startListeningSession } from "@/utils/listeningSession";

const GOSEN = { slug: "radio-gosen", title: "Radio Gosen", id: 7 };

describe("startListeningSession", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
  });
  afterEach(() => vi.useRealTimers());

  it("reports the start once the listening has lasted the minimum", () => {
    startListeningSession(GOSEN);
    vi.advanceTimersByTime(MIN_REPORTED_LISTEN_MS - 1);
    expect(started).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(started).toHaveBeenCalledExactlyOnceWith("radio-gosen", "Radio Gosen", 7);
  });

  it("reports nothing for a stretch under the minimum", () => {
    for (const reason of ["stop", "station_switch", "tab_closed"] as const) {
      const session = startListeningSession(GOSEN);
      vi.advanceTimersByTime(MIN_REPORTED_LISTEN_MS - 1);
      session.end(reason);
      vi.advanceTimersByTime(60_000);
    }
    expect(started).not.toHaveBeenCalled();
    expect(stopped).not.toHaveBeenCalled();
    expect(stoppedBeacon).not.toHaveBeenCalled();
  });

  it("reports the stop with how long it lasted and why it ended", () => {
    const session = startListeningSession(GOSEN);
    vi.advanceTimersByTime(125_400);
    session.end("station_switch");
    expect(started).toHaveBeenCalledTimes(1);
    expect(stopped).toHaveBeenCalledExactlyOnceWith("radio-gosen", "Radio Gosen", 125.4, "station_switch", 7, undefined);
    expect(stoppedBeacon).not.toHaveBeenCalled();
  });

  it("says what stopped the playback", () => {
    const session = startListeningSession(GOSEN);
    vi.advanceTimersByTime(20_000);
    session.end("stop", "media_controls");
    expect(stopped).toHaveBeenCalledExactlyOnceWith("radio-gosen", "Radio Gosen", 20, "stop", 7, "media_controls");
  });

  it("sends a closing tab's stop as a beacon", () => {
    const session = startListeningSession(GOSEN);
    vi.advanceTimersByTime(30_000);
    session.end("tab_closed");
    expect(stoppedBeacon).toHaveBeenCalledExactlyOnceWith("radio-gosen", "Radio Gosen", 30, "tab_closed", 7);
    expect(stopped).not.toHaveBeenCalled();
  });

  it("reports the start with the stop when the timer ran late", () => {
    const session = startListeningSession(GOSEN);
    // A tab asleep in the background: the clock moved, the timer did not fire
    vi.setSystemTime(Date.now() + 45_000);
    session.end("stop", "listener");
    expect(started).toHaveBeenCalledTimes(1);
    expect(stopped).toHaveBeenCalledExactlyOnceWith("radio-gosen", "Radio Gosen", 45, "stop", 7, "listener");
    vi.advanceTimersByTime(60_000);
    expect(started).toHaveBeenCalledTimes(1);
  });

  it("ends only once", () => {
    const session = startListeningSession(GOSEN);
    vi.advanceTimersByTime(20_000);
    session.end("stop");
    session.end("tab_closed");
    expect(stopped).toHaveBeenCalledTimes(1);
    expect(stoppedBeacon).not.toHaveBeenCalled();
  });

  it("reports nothing more once another play took its place", () => {
    const early = startListeningSession(GOSEN);
    vi.advanceTimersByTime(3_000);
    early.abandon();
    vi.advanceTimersByTime(60_000);
    early.end("stop");
    expect(started).not.toHaveBeenCalled();
    expect(stopped).not.toHaveBeenCalled();
  });
});
