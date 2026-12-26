// Who gets PostHog's recorder. Both parts run the installed posthog-js, so an upgrade that decides differently, or reads
// its settings elsewhere, fails here instead of quietly changing whose sessions are recorded.
import { createHash } from "node:crypto";
import { sampleOnProperty } from "@posthog/browser-common/utils/sampling";
import type { PostHog, SessionRecordingPersistedConfig } from "posthog-js";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { isSampledOut, recordOnlySampledSessions } from "@/utils/replaySampling";

const HOUR = 3_600_000;

/** Session ids as posthog-js makes them (UUIDv7), the same ones on every run. */
const sessionIds = Array.from({ length: 3000 }, (_, i) => {
  const h = createHash("sha1").update(String(i)).digest("hex");
  return `019f${h.slice(0, 4)}-${h.slice(4, 8)}-7${h.slice(8, 11)}-a${h.slice(11, 14)}-${h.slice(14, 26)}`;
});

const settings = (over: Partial<SessionRecordingPersistedConfig> = {}) =>
  ({ enabled: true, sampleRate: 0, ...over }) as SessionRecordingPersistedConfig;

describe("isSampledOut", () => {
  it.each([0, 0.07, 0.15, 0.29, 0.5, 0.57, 1])("agrees with the recorder at a rate of %d", (sampleRate) => {
    const wrong = sessionIds.filter(
      (id) => isSampledOut(settings({ sampleRate }), id) === sampleOnProperty(id, sampleRate),
    );
    expect(wrong).toEqual([]);
  });

  it("leaves no one out without a sample rate, or before the settings arrive", () => {
    expect(isSampledOut(settings({ sampleRate: null }), sessionIds[0])).toBe(false);
    expect(isSampledOut(undefined, sessionIds[0])).toBe(false);
  });

  it("leaves it to the recorder when a trigger can start it", () => {
    const group = { id: "g", name: "g", sampleRate: 0, conditions: { matchType: "any" as const } };
    expect(isSampledOut(settings({ linkedFlag: "flag" }), sessionIds[0])).toBe(false);
    expect(isSampledOut(settings({ eventTriggers: ["play"] }), sessionIds[0])).toBe(false);
    expect(isSampledOut(settings({ urlTriggers: [{ url: "/x", matching: "regex" }] }), sessionIds[0])).toBe(false);
    expect(isSampledOut(settings({ version: 2, triggerGroups: [group] }), sessionIds[0])).toBe(false);
    // none set, as PostHog sends it
    expect(isSampledOut(settings({ linkedFlag: null, eventTriggers: [], urlTriggers: [] }), sessionIds[0])).toBe(true);
  });
});

describe("recordOnlySampledSessions", () => {
  let sampleRate: string; // the project's, as PostHog sends it
  let requested: string[]; // the scripts this page asked for
  let recording: boolean;

  // What posthog-js touches of a browser. A script runs as soon as it's added; the only one is the recorder.
  const stored = new Map<string, string>();
  const storage = {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => void stored.set(key, value),
    removeItem: (key: string) => void stored.delete(key),
  };
  const recorder = {
    get isStarted() { return recording; },
    start: () => { recording = true; },
    stop: () => { recording = false; },
  };
  const extensions: Record<string, unknown> = {};
  const listeners = { addEventListener: () => {}, removeEventListener: () => {} };
  const window = {
    ...listeners,
    __PosthogExtensions__: extensions,
    location: new URL("https://www.radiocrestin.ro/"),
    navigator: {},
    localStorage: storage,
    sessionStorage: storage,
    document: {
      ...listeners,
      body: {},
      cookie: "",
      createElement: () => ({}),
      querySelectorAll: () => [],
      head: {
        appendChild: (script: { src: string; onload: () => void }) => {
          requested.push(script.src);
          Object.assign(extensions, { rrweb: { record: () => {} }, initSessionRecording: () => recorder });
          script.onload();
        },
      },
    },
    fetch: async () => ({
      status: 200,
      text: async () => JSON.stringify({ hasFeatureFlags: false, sessionRecording: { sampleRate, linkedFlag: null } }),
    }),
  };

  /** A page load, up to where `init` has returned: what PostHog sends for this page comes with `settingsArrive`. */
  const openPage = async (): Promise<PostHog> => {
    requested = [];
    recording = false;
    Object.assign(extensions, { rrweb: undefined, initSessionRecording: undefined });
    const { default: posthog } = await import("posthog-js");
    // Named, or a second `init` does nothing
    const ph = posthog.init("token", {
      api_host: "https://k.test",
      defaults: "2026-01-30",
      disable_session_recording: true,
      session_idle_timeout_seconds: (4 * HOUR) / 1000,
      persistence: "localStorage",
      autocapture: false,
      capture_pageview: false,
    }, `page-${Math.random()}`);
    recordOnlySampledSessions(ph);
    return ph;
  };
  const settingsArrive = () => vi.advanceTimersByTimeAsync(100);
  /** What any event does to the session: a new one after 4 idle hours. */
  const captureEvent = (ph: PostHog) => ph.sessionManager!.checkAndGetSessionAndWindowId().sessionId;

  beforeEach(() => {
    vi.useFakeTimers();
    stored.clear();
    for (const [name, value] of Object.entries({ ...window, window, self: window })) vi.stubGlobal(name, value);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("never loads the recorder in a session that is left out", async () => {
    sampleRate = "0";
    await openPage();
    await settingsArrive();
    expect(requested).toEqual([]);
    // the next page has the settings from the start
    await openPage();
    await settingsArrive();
    expect(requested).toEqual([]);
  });

  it("loads it for the others when posthog-js would: once the settings are there, on the next page at once", async () => {
    sampleRate = "1";
    await openPage();
    expect(requested).toEqual([]);
    await settingsArrive();
    expect(requested).toHaveLength(1);
    expect(recording).toBe(true);
    await openPage();
    expect(requested).toHaveLength(1);
    expect(recording).toBe(true);
  });

  it("follows a changed sample rate as soon as it arrives", async () => {
    sampleRate = "1";
    await openPage();
    await settingsArrive();
    sampleRate = "0";
    await openPage();
    await settingsArrive();
    expect(recording).toBe(false);
    sampleRate = "1";
    await openPage();
    await settingsArrive();
    expect(recording).toBe(true);
  });

  it("leaves posthog-js's own start and stop working", async () => {
    sampleRate = "0";
    const ph = await openPage();
    await settingsArrive();
    ph.startSessionRecording();
    expect(recording).toBe(true);
    ph.stopSessionRecording();
    expect(recording).toBe(false);
  });

  it("decides again for a new session on the same page", async () => {
    sampleRate = "0.5";
    const ph = await openPage();
    await settingsArrive();
    for (let i = 0; i < 30; i++) {
      await vi.advanceTimersByTimeAsync(5 * HOUR);
      const sessionId = captureEvent(ph);
      await settingsArrive();
      expect(recording).toBe(sampleOnProperty(sessionId, 0.5));
    }
  });

  it("decides for the new session, not the expired one, when the visitor comes back later", async () => {
    sampleRate = "0.5";
    for (let i = 0; i < 30; i++) {
      const sessionId = captureEvent(await openPage());
      await settingsArrive();
      expect(requested).toHaveLength(sampleOnProperty(sessionId, 0.5) ? 1 : 0);
      vi.setSystemTime(Date.now() + 5 * HOUR); // the page is closed: its timers don't run
    }
  });
});
