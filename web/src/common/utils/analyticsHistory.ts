// What this browser already told PostHog, kept in localStorage so the same thing is not sent again: past
// 1,000,000 events a month PostHog drops every event until the month ends.

export type PersonProperties = Record<string, unknown>;

const OPENED_STATIONS_KEY = "ph_opened_stations";
const SENT_PERSON_PROPERTIES_KEY = "ph_sent_person_properties";

/**
 * The stations opened in the visit `sessionId` once `slug` joins them, as stored; null when it is one of them
 * already. Another visit starts the list again.
 */
export const withOpenedStation = (stored: string | null, sessionId: string, slug: string): string | null => {
  let opened: string[] = [];
  try {
    const visit = stored ? JSON.parse(stored) : null;
    if (visit?.session === sessionId && Array.isArray(visit.slugs)) opened = visit.slugs;
  } catch {
    // Unreadable: the list starts again
  }
  if (opened.includes(slug)) return null;
  return JSON.stringify({ session: sessionId, slugs: [...opened, slug] });
};

/**
 * Whether this visit (PostHog's session, so every tab of it) opens `slug` for the first time, which it then
 * remembers. Without storage every open is the first.
 */
export const isFirstOpenThisVisit = (sessionId: string, slug: string): boolean => {
  try {
    const next = withOpenedStation(localStorage.getItem(OPENED_STATIONS_KEY), sessionId, slug);
    if (next === null) return false;
    localStorage.setItem(OPENED_STATIONS_KEY, next);
  } catch {
    // Storage blocked: every open is reported
  }
  return true;
};

/** The properties of `current` whose value is not the one last sent, or null when all are. */
export const changedPersonProperties = (
  sent: PersonProperties | null,
  current: PersonProperties,
): PersonProperties | null => {
  const changed = Object.entries(current).filter(
    ([key, value]) => JSON.stringify(sent?.[key]) !== JSON.stringify(value),
  );
  return changed.length > 0 ? Object.fromEntries(changed) : null;
};

/** The person properties this browser last sent; null when it sent none, or storage is blocked. */
export const sentPersonProperties = (): PersonProperties | null => {
  try {
    const stored = JSON.parse(localStorage.getItem(SENT_PERSON_PROPERTIES_KEY) ?? "null");
    return stored && typeof stored === "object" && !Array.isArray(stored) ? stored : null;
  } catch {
    return null;
  }
};

/** Call once `properties` went to PostHog, on their own or in an event's `$set`. */
export const rememberSentPersonProperties = (properties: PersonProperties) => {
  try {
    localStorage.setItem(
      SENT_PERSON_PROPERTIES_KEY,
      JSON.stringify({ ...sentPersonProperties(), ...properties }),
    );
  } catch {
    // Storage blocked: they are sent again on the next page
  }
};
