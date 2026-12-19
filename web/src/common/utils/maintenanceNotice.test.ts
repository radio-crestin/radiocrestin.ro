import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  closeNotice,
  forgetClosedNotice,
  noticeClosed,
  noticeCopy,
  subscribeNoticeClosed,
  untilTime,
} from "@/utils/maintenanceNotice";

const maintenance = (until: string | null = null) => ({
  message: "Posturile vor reveni în curând",
  messages: {},
  retryAfterSeconds: 300,
  until,
});

// A sessionStorage for the test (Node has none)
const stored = new Map<string, string>();
vi.stubGlobal("sessionStorage", {
  getItem: (key: string) => stored.get(key) ?? null,
  setItem: (key: string, value: string) => void stored.set(key, value),
  removeItem: (key: string) => void stored.delete(key),
});

beforeEach(() => {
  forgetClosedNotice();
  stored.clear();
});

describe("noticeCopy", () => {
  it("is the site's own text, not the API's", () => {
    expect(noticeCopy("ro")).toMatchObject({
      title: "Radio Creștin este în mentenanță",
      body: "De obicei, posturile se aud în continuare, dar unele părți ale site-ului s-ar putea să nu funcționeze o vreme.",
    });
    expect(noticeCopy("en")).toMatchObject({
      title: "Radio Crestin is under maintenance",
      body: "The stations normally keep playing, but parts of the website may not work for a while.",
    });
    expect(noticeCopy("de").title).toBe("Radio Creștin este în mentenanță");
  });

  it("says when it ends, if the API knows", () => {
    expect(noticeCopy("ro").backBy("18:30")).toBe("Revenim complet în jurul orei 18:30.");
  });
});

describe("untilTime", () => {
  it("is the end in Bucharest time", () => {
    expect(untilTime("2026-12-12T16:30:00Z")).toBe("18:30");
  });

  it("is null when the API doesn't say, or says nonsense", () => {
    expect(untilTime(null)).toBeNull();
    expect(untilTime("")).toBeNull();
    expect(untilTime("soon")).toBeNull();
  });
});

describe("closing the notification", () => {
  it("stays closed for the rest of this maintenance", () => {
    const now = maintenance();
    expect(noticeClosed(now)).toBe(false);
    closeNotice(now);
    expect(noticeClosed(now)).toBe(true);
    expect(noticeClosed({ ...now })).toBe(true);
  });

  it("shows again for a maintenance with another announced end", () => {
    closeNotice(maintenance("2026-12-12T16:30:00Z"));
    expect(noticeClosed(maintenance("2026-12-13T16:30:00Z"))).toBe(false);
  });

  it("shows again once a maintenance ended and the next began", () => {
    closeNotice(maintenance());
    forgetClosedNotice();
    expect(noticeClosed(maintenance())).toBe(false);
  });

  it("is remembered in sessionStorage, so a reload keeps it closed", () => {
    closeNotice(maintenance("2026-12-12T16:30:00Z"));
    expect(stored.get("rc-maintenance-notice-closed")).toBe("2026-12-12T16:30:00Z");
  });

  it("tells the subscribers (every notice on the page hides at once)", () => {
    const listener = vi.fn();
    const stop = subscribeNoticeClosed(listener);
    closeNotice(maintenance());
    expect(listener).toHaveBeenCalledTimes(1);
    stop();
    forgetClosedNotice();
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("is never closed without a maintenance", () => {
    expect(noticeClosed(null)).toBe(false);
  });
});
