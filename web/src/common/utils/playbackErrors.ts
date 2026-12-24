import { captureException } from "@/utils/posthog";

const reported = new Set<string>();

/**
 * Reports a playback error the first time it happens on this page load.
 *
 * A stream that keeps failing is one problem: one visitor's player sent 3,130 of these in 23 minutes, and past
 * 1,000,000 events a month PostHog drops every event. Each time the player gives up is still reported, as
 * `station_unreachable`.
 */
export const reportPlaybackError = (error: Error, context = "") => {
  const key = `${context}|${error.name}|${error.message}`;
  if (reported.has(key)) return;
  reported.add(key);
  captureException(error, context || undefined);
};
