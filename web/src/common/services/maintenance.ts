// A planned maintenance of the Radio Creștin servers. Cloudflare then answers
// every GET to the API (and to the HLS hosts) with a 404 whose JSON body says
// so: `{"error": "maintenance", "message": …, "messages": {"ro": …, "en": …},
// "retry_after_seconds": …, "until": …, "errors": [{"extensions":
// {"maintenance": true, …}}]}`. POST and OPTIONS get a bare 405, so only a
// plain GET can tell. Only that body means maintenance: a network failure, a
// timeout or a 5xx without it is an ordinary outage. The site shows its own
// text (utils/maintenanceNotice.ts): the API's says the stations are down,
// while they keep playing.

export interface IMaintenance {
  /** The API's own text, in Romanian. */
  message: string;
  /** The same text per language code ("ro", "en"). */
  messages: Record<string, string>;
  retryAfterSeconds: number | null;
  /** When it should end (ISO date), if the API knows. */
  until: string | null;
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  !!value && typeof value === "object" && !Array.isArray(value);

const text = (value: unknown): string => (typeof value === "string" ? value : "");

const saysMaintenance = (body: Record<string, unknown>): boolean =>
  body.error === "maintenance" ||
  (Array.isArray(body.errors) &&
    body.errors.some((error) => isRecord(error) && isRecord(error.extensions) && error.extensions.maintenance === true));

/** The maintenance a parsed response body announces; null for any other body. */
export const maintenanceFromBody = (body: unknown): IMaintenance | null => {
  if (!isRecord(body) || !saysMaintenance(body)) return null;
  const messages: Record<string, string> = {};
  if (isRecord(body.messages)) {
    for (const [lang, message] of Object.entries(body.messages)) {
      if (text(message)) messages[lang] = text(message);
    }
  }
  const retryAfter = body.retry_after_seconds;
  return {
    message: text(body.message),
    messages,
    retryAfterSeconds: typeof retryAfter === "number" && retryAfter > 0 ? retryAfter : null,
    until: text(body.until) || null,
  };
};

/** The maintenance a raw response body announces; null when it is not that JSON. */
export const maintenanceFromText = (body: string | null | undefined): IMaintenance | null => {
  if (!body || !body.includes("maintenance")) return null;
  try {
    return maintenanceFromBody(JSON.parse(body));
  } catch {
    return null;
  }
};

/** Reads an unsuccessful response's body (a copy of it): the maintenance it announces, if any. */
export const maintenanceFromResponse = async (response: Response): Promise<IMaintenance | null> => {
  if (response.ok) return null;
  try {
    const copy = typeof response.clone === "function" ? response.clone() : response;
    return maintenanceFromText(await copy.text());
  } catch {
    return null;
  }
};

// Every service that meets the maintenance body tells the listeners (the
// station poller, which puts the site in maintenance mode).
const listeners = new Set<(info: IMaintenance) => void>();

export const reportMaintenance = (info: IMaintenance) => {
  listeners.forEach((listener) => listener(info));
};

/** Calls `listener` whenever an API answer announces maintenance; returns the unsubscribe. */
export const onMaintenance = (listener: (info: IMaintenance) => void): (() => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};
