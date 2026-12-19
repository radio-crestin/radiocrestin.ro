// The maintenance notification: its text (the site's own: the API's says the
// stations are down, while they keep playing) and whether the visitor closed
// it. Closed stays closed for the rest of this maintenance in this tab
// (sessionStorage); a new maintenance shows it again.

import type { IMaintenance } from "@/services/maintenance";

interface NoticeCopy {
  title: string;
  body: string;
  close: string;
  backBy: (time: string) => string;
}

const COPY: Record<"ro" | "en", NoticeCopy> = {
  ro: {
    title: "Radio Creștin este în mentenanță",
    body: "De obicei, posturile se aud în continuare, dar unele părți ale site-ului s-ar putea să nu funcționeze o vreme.",
    close: "Închide notificarea",
    backBy: (time) => `Revenim complet în jurul orei ${time}.`,
  },
  en: {
    title: "Radio Crestin is under maintenance",
    body: "The stations normally keep playing, but parts of the website may not work for a while.",
    close: "Close the notification",
    backBy: (time) => `Everything should be back by about ${time}.`,
  },
};

/** The notification's text in the page's language (Romanian unless English). */
export const noticeCopy = (lang: string): NoticeCopy => (lang === "en" ? COPY.en : COPY.ro);

const BUCHAREST_TIME = new Intl.DateTimeFormat("ro-RO", {
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Europe/Bucharest",
});

/** When the API says the maintenance ends, as "18:30" Bucharest time; null when it doesn't say. */
export const untilTime = (until: string | null | undefined): string | null => {
  if (!until) return null;
  const at = new Date(until);
  return Number.isNaN(at.getTime()) ? null : BUCHAREST_TIME.format(at);
};

const CLOSED_KEY = "rc-maintenance-notice-closed";
const listeners = new Set<() => void>();
// Also kept in memory, for browsers that refuse sessionStorage
let closedInMemory: string | null = null;

// What tells this maintenance from the next: its announced end, else nothing
// (forgetClosedNotice, at the API's first normal answer, separates those).
const maintenanceKey = (info: IMaintenance) => info.until ?? "";

const readStored = (): string | null => {
  try {
    return sessionStorage.getItem(CLOSED_KEY);
  } catch {
    return null;
  }
};

const writeStored = (value: string | null) => {
  try {
    if (value === null) sessionStorage.removeItem(CLOSED_KEY);
    else sessionStorage.setItem(CLOSED_KEY, value);
  } catch {
    // No storage (blocked, or on the server): memory only
  }
};

const setClosed = (value: string | null) => {
  closedInMemory = value;
  writeStored(value);
  listeners.forEach((listener) => listener());
};

/** Whether the visitor closed the notification during this maintenance, in this tab. */
export const noticeClosed = (info: IMaintenance | null | undefined): boolean => {
  if (!info) return false;
  const key = maintenanceKey(info);
  return closedInMemory === key || readStored() === key;
};

export const closeNotice = (info: IMaintenance) => setClosed(maintenanceKey(info));

/** Maintenance is over: the next one shows the notification again. */
export const forgetClosedNotice = () => setClosed(null);

export const subscribeNoticeClosed = (listener: () => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};
