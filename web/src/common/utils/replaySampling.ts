import type { PostHog, SessionRecordingPersistedConfig } from "posthog-js";

// posthog-js downloads its recorder for every visitor, serializes the whole page (~670 ms for 20,000 elements at 6× CPU)
// and only then drops the sessions the project's sample rate leaves out. The choice is a hash of the session id, so it
// is made here first, and those visitors never load the recorder.

/** Whether the project's replay settings, as posthog-js stores them, leave a session out. */
export const isSampledOut = (
  settings: SessionRecordingPersistedConfig | undefined,
  sessionId: string,
): boolean => {
  // Settings still on their way, or everyone is recorded
  if (settings?.sampleRate == null) return false;
  // A trigger can start a recording in any session: only the recorder can tell
  const { linkedFlag, urlTriggers, eventTriggers, triggerGroups } = settings;
  if (linkedFlag || urlTriggers?.length || eventTriggers?.length || triggerGroups?.length) return false;

  // The recorder's own choice (`sampleOnProperty`, not exported by posthog-js), to keep recording the same sessions
  let hash = 0;
  for (let i = 0; i < sessionId.length; i++) {
    hash = ((hash << 5) - hash + sessionId.charCodeAt(i)) | 0;
  }
  return Math.abs(hash) % 100 >= 100 * settings.sampleRate;
};

/**
 * Call right after `init` with `disable_session_recording: true`, or the recorder is already loading by then.
 *
 * posthog-js reads that flag each time it is about to start or restart the recorder: when the settings arrive, when
 * they change, on a new session. As a getter it answers for the session at hand; the rest stays posthog-js's own.
 */
export const recordOnlySampledSessions = (ph: PostHog) => {
  // An expired session gives way to the new one now, not with the first event: the old id would decide
  ph.sessionManager?.checkAndGetSessionAndWindowId();
  Object.defineProperty(ph.config, "disable_session_recording", {
    get: () => isSampledOut(ph.get_property("$session_recording_remote_config"), ph.get_session_id()),
    // startSessionRecording() and stopSessionRecording() set it, and still have the last word
    set: (value) => Object.defineProperty(ph.config, "disable_session_recording", { value, writable: true }),
  });
  const start = () => ph.sessionRecording?.startIfEnabledOrStop();
  start();
  // Every new session is decided again, once a running recorder has closed the old one
  ph.onSessionId((_sessionId, _windowId, change) => {
    if (change) queueMicrotask(start); // without one, it's the current session being reported
  });
};
