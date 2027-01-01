// SPEC "Order and rotation": the server's order is kept, the visit starts at the rotation's item
// with the rest following in order, paging stops at the ends of that sequence, and the optional
// autoplay runs only when nobody is looking at or using the card.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { IAnnouncementsSnapshot } from "@/models/Announcement";
import { autoplaySeconds, pageTarget, rotateFrom, stationFirst } from "@/utils/announcements";
import { renderCard } from "./ssr";
import { autoplayCanRun, type AutoplayState } from "./useAutoplay";

describe("the visit's sequence", () => {
  const order = ["a", "b", "c", "d"];

  it("is the server's order rotated to the start item", () => {
    expect(rotateFrom(order, 0)).toEqual(["a", "b", "c", "d"]);
    expect(rotateFrom(order, 2)).toEqual(["c", "d", "a", "b"]);
    expect(rotateFrom(order, 3)).toEqual(["d", "a", "b", "c"]);
    expect(rotateFrom([], 2)).toEqual([]);
    expect(order).toEqual(["a", "b", "c", "d"]); // never re-sorted in place
  });

  it("reaches every item with next, and stops at both ends", () => {
    for (let start = 0; start < order.length; start++) {
      const seq = rotateFrom(order, start);
      const visited = [seq[0]];
      let i: number | null = 0;
      while ((i = pageTarget(i, seq.length, 1)) !== null) visited.push(seq[i]);
      expect([...visited].sort()).toEqual(order);
      expect(pageTarget(0, seq.length, -1)).toBeNull();
      expect(pageTarget(seq.length - 1, seq.length, 1)).toBeNull();
    }
  });
});

describe("autoplay_seconds", () => {
  it("is off unless a positive number, and kept within 3–60", () => {
    for (const off of [undefined, null, 0, -5, "x", NaN]) expect(autoplaySeconds({ autoplay_seconds: off })).toBe(0);
    expect(autoplaySeconds(undefined)).toBe(0);
    expect(autoplaySeconds({ autoplay_seconds: 1 })).toBe(3);
    expect(autoplaySeconds({ autoplay_seconds: 8 })).toBe(8);
    expect(autoplaySeconds({ autoplay_seconds: 600 })).toBe(60);
  });
});

describe("autoplayCanRun", () => {
  const running: AutoplayState = {
    seconds: 5,
    count: 3,
    active: 0,
    reducedMotion: false,
    stopped: false,
    engaged: false,
    tabHidden: false,
    onScreen: true,
  };

  it("runs with several items, on screen, untouched", () => {
    expect(autoplayCanRun(running)).toBe(true);
    expect(autoplayCanRun({ ...running, active: 1 })).toBe(true);
  });

  it.each([
    ["off", { seconds: 0 }],
    ["a single item", { count: 1 }],
    ["before the card takes over", { active: null }],
    ["at the last item (no wrap)", { active: 2 }],
    ["reduced motion", { reducedMotion: true }],
    ["after a user page or dismiss", { stopped: true }],
    ["while hovered, touched or focused", { engaged: true }],
    ["in a background tab", { tabHidden: true }],
    ["while less than half of the card is on screen", { onScreen: false }],
  ])("waits: %s", (_, change) => {
    expect(autoplayCanRun({ ...running, ...change })).toBe(false);
  });
});

describe("the card's markup", () => {
  const snapshot = (autoplay: number) =>
    ({
      built_at: 1,
      settings: { rotation_mode: "rotate", autoplay_seconds: autoplay },
      announcements: ["a", "b", "c"].map((slug) => ({ slug, title: slug.toUpperCase(), dismissible: true })),
    }) as unknown as IAnnouncementsSnapshot;
  const slides = (html: string) => [...html.matchAll(/<section data-ann="(\w)"([^>]*)>/g)].map((m) => [m[1], m[2]]);

  it("with autoplay, lays every slide out in one cell, only the first visible", () => {
    const html = renderCard(snapshot(5));
    expect(html).toContain("ann-viewport ann-stack");
    const [first, ...rest] = slides(html);
    expect(first[0]).toBe("a");
    expect(first[1]).toContain("data-ann-a");
    expect(first[1]).not.toContain("style=");
    for (const [, attrs] of rest) {
      expect(attrs).toContain('style="--h:hidden"');
      expect(attrs).not.toContain("display:none");
    }
  });

  it("without autoplay, shows only the current slide", () => {
    const html = renderCard(snapshot(0));
    expect(html).not.toContain("ann-stack");
    const [, ...rest] = slides(html);
    for (const [, attrs] of rest) expect(attrs).toContain("display:none");
  });
});

describe('"Ascunde" on the home card', () => {
  const item = (slug: string, station?: string) =>
    ({ slug, title: slug, dismissible: true, ...(station && { placement: "station", station_slugs: [station] }) });
  const snapshot = (announcements: object[], rotation_mode = "rotate") =>
    ({ built_at: 1, settings: { rotation_mode }, announcements }) as unknown as IAnnouncementsSnapshot;
  const abc = [item("a"), item("b"), item("c"), item("news", "radio-x")];

  beforeEach(() => {
    const data = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => void data.set(k, v),
      removeItem: (k: string) => void data.delete(k),
    });
    const addEventListener = () => {};
    vi.stubGlobal("window", { matchMedia: () => ({ matches: false, addEventListener }), addEventListener, setInterval: () => 0, setTimeout: () => 0 });
    vi.stubGlobal("document", { addEventListener, visibilityState: "visible" });
    vi.stubGlobal("location", { search: "", origin: "https://www.radiocrestin.ro" });
    vi.stubGlobal("navigator", { language: "ro-RO" });
    vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));
  });
  afterEach(() => vi.unstubAllGlobals());

  /** A page load on the same device: fresh modules, the same localStorage. */
  const load = async (page: IAnnouncementsSnapshot) => {
    vi.resetModules();
    const view = await import("./view");
    const { default: useActions } = await import("./useAnnouncementActions");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const { createElement } = await import("react");
    view.decideFor(page);
    /** The home card's sequence, from the slide it starts on. */
    const card = () => {
      const { h, k } = view.decidedView();
      return rotateFrom(h, k);
    };
    const hide = (slug: string, stationSlug: string | null = null) => {
      const Host = () => {
        const actions = useActions({ stationSlug, positionOf: () => 0, remove: view.removeAnnouncement });
        actions.onDismiss(page.announcements.find((a) => a.slug === slug)!);
        return null;
      };
      renderToStaticMarkup(createElement(Host));
    };
    const { default: store } = await import("@/store/useAnnouncementsStore");
    const see = (slug: string) => store.getState().countImpression(slug);
    return { card, hide, see, pick: view.decideFor, all: () => view.decidedView().v };
  };

  it("empties the card, and the next loads show the ones not hidden, each in its turn", async () => {
    let page = await load(snapshot(abc));
    expect(page.card()).toEqual(["a", "b", "c"]);
    page.hide("a");
    expect(page.card()).toEqual([]);

    page = await load(snapshot(abc));
    expect(page.card()).toEqual(["b", "c"]);
    page.hide("b");
    expect(page.card()).toEqual([]);

    page = await load(snapshot(abc));
    expect(page.card()).toEqual(["c"]);
    page.hide("c");
    expect((await load(snapshot(abc))).card()).toEqual([]);
  });

  it("goes on with the one after it when the visitor paged to it first, also from the last", async () => {
    let page = await load(snapshot(abc));
    page.hide("c");
    page = await load(snapshot(abc));
    expect(page.card()).toEqual(["a", "b"]);
    page = await load(snapshot(abc));
    expect(page.card()).toEqual(["b", "a"]);
    page.hide("b");
    expect((await load(snapshot(abc))).card()).toEqual(["a"]);
  });

  it("goes on with the one after it, also when others were seen for the last time", async () => {
    const once = (slug: string) => ({ ...item(slug), max_impressions: 1 });
    const list = snapshot([once("a"), item("b"), once("c"), item("d"), item("e")]);
    const page = await load(list);
    page.see("a");
    page.see("c");
    page.hide("b");
    expect((await load(list)).card()).toEqual(["d", "e"]);
    expect((await load(list)).card()).toEqual(["e", "d"]);
  });

  it("goes on with the one after it from a station's page too, whose own ones change no turn", async () => {
    const all = snapshot([...abc, item("more", "radio-x")]);
    let page = await load(stationFirst(all, "radio-x"));
    expect(page.card()).toEqual(["news", "more", "a", "b", "c"]);
    page.hide("b");
    page = await load(stationFirst(all, "radio-x"));
    page.hide("news");
    expect((await load(all)).card()).toEqual(["c", "a"]);
  });

  it("stays hidden when a tab opened before it goes on counting", async () => {
    const first = await load(snapshot(abc));
    const second = await load(snapshot(abc));
    first.hide("a");
    second.see("b");
    second.pick(snapshot(abc));
    expect((await load(snapshot(abc))).card()).not.toContain("a");
  });

  it("stays away when another station is picked, until a page load", async () => {
    const page = await load(snapshot(abc));
    page.hide("a");
    page.pick(snapshot(abc));
    page.pick(snapshot([item("own"), ...abc], "fixed"));
    expect(page.card()).toEqual([]);
    expect((await load(snapshot(abc))).card()).toEqual(["b", "c"]);
  });

  it("leaves the station bells alone, and a station's sheet leaves the card alone", async () => {
    const page = await load(snapshot(abc));
    page.hide("news", "radio-x");
    expect(page.card()).toEqual(["a", "b", "c"]);
    const other = await load(snapshot([...abc, item("more", "radio-x")]));
    other.hide("b");
    expect(other.all()).toEqual(["more"]);
  });
});
