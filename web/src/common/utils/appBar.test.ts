import { afterEach, describe, expect, it, vi } from "vitest";
import { appBarHref, appleBannerContent, inlineCall, setAppPlace, showAppBar, wireAppBar } from "./appBar";

const astroFiles = import.meta.glob<string>("/src/**/*.astro", { query: "?raw", import: "default", eager: true });
const ANDROID = "Mozilla/5.0 (Linux; Android 15; Pixel 8) AppleWebKit/537.36 Chrome/143.0.0.0 Mobile Safari/537.36";
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1";
const COMPUTER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/143.0.0.0 Safari/537.36";

/** A page with both offers, as far as the code sees it. The inline scripts run from their text, as in the page. */
function page({ userAgent = ANDROID, place = "", standalone = false, storage = new Map<string, string>() as Map<string, string> | null } = {}) {
  const attributes = new Set<string>();
  const button = { click: () => {}, addEventListener: (_: string, fn: () => void) => { button.click = fn; } };
  const link = { value: appBarHref(place), setAttribute: (_: string, value: string) => { link.value = value; } };
  const tag = { value: appleBannerContent(place), setAttribute: (_: string, value: string) => { tag.value = value; } };
  const elements: Record<string, unknown> = { "#app-bar button": button, "#app-bar a": link, 'meta[name="apple-itunes-app"]': tag };
  const store = () => {
    if (!storage) throw new Error("storage is blocked");
    return storage;
  };
  vi.stubGlobal("navigator", { userAgent });
  vi.stubGlobal("matchMedia", () => ({ matches: standalone }));
  vi.stubGlobal("localStorage", { getItem: (k: string) => store().get(k) ?? null, setItem: (k: string, v: string) => store().set(k, v) });
  vi.stubGlobal("document", {
    documentElement: { setAttribute: (name: string) => attributes.add(name), removeAttribute: (name: string) => attributes.delete(name) },
    querySelector: (selector: string) => elements[selector] ?? null,
  });
  const back = { toThisPage: () => {} };
  vi.stubGlobal("window", {
    addEventListener: (_: string, fn: (event: { persisted: boolean }) => void) => { back.toThisPage = () => fn({ persisted: true }); },
  });
  (0, eval)(inlineCall(showAppBar));
  (0, eval)(inlineCall(wireAppBar));
  return { shown: () => attributes.has("data-app-bar"), button, link, tag, back };
}

afterEach(() => vi.unstubAllGlobals());

describe("Apple's banner", () => {
  it("names our app, and the page's place in it", () => {
    expect(appleBannerContent("")).toBe("app-id=6451270471");
    expect(appleBannerContent("radio-gosen")).toBe("app-id=6451270471, app-argument=radiocrestin://radio-gosen");
    expect(appleBannerContent("story/cantec-nou")).toBe("app-id=6451270471, app-argument=radiocrestin://story/cantec-nou");
  });

  it("is on every page once: in the one layout that writes a page", () => {
    const withHtml = Object.entries(astroFiles).filter(([, source]) => source.includes("<html"));
    expect(withHtml.map(([file]) => file)).toEqual(["/src/layouts/BaseLayout.astro"]);
    const all = Object.values(astroFiles).join("\n");
    expect(all.match(/name="apple-itunes-app"/g)).toHaveLength(1);
    expect(all.match(/<AndroidAppBar /g)).toHaveLength(1);
  });
});

describe("Android's bar", () => {
  it("shows on Android only, and not in the website added to the home screen", () => {
    expect(page().shown()).toBe(true);
    expect(page({ userAgent: IPHONE }).shown()).toBe(false);
    expect(page({ userAgent: COMPUTER }).shown()).toBe(false);
    expect(page({ standalone: true }).shown()).toBe(false);
  });

  it("is part of the winter night on every page whose header is one", () => {
    const night = Object.entries(astroFiles).filter(([, source]) => source.includes("<RadioApp "));
    expect(night.length).toBeGreaterThan(0);
    // A station's pages are by themselves (BaseLayout's default)
    const silent = night.filter(([file, source]) => !file.includes("[station_slug]") && !/<BaseLayout [^>]*winterNight>/.test(source));
    expect(silent.map(([file]) => file)).toEqual([]);
  });

  it("stays away once closed", () => {
    const storage = new Map<string, string>();
    const first = page({ storage });
    first.button.click();
    expect(first.shown()).toBe(false);
    expect(page({ storage }).shown()).toBe(false);
  });

  it("stays away on an earlier page that Back brings as it was left", () => {
    const storage = new Map<string, string>();
    const earlier = page({ storage });
    earlier.back.toThisPage();
    expect(earlier.shown()).toBe(true);
    storage.set("app-bar-closed", "1");
    earlier.back.toThisPage();
    expect(earlier.shown()).toBe(false);
  });

  it("shows and closes where the browser blocks storage", () => {
    const blocked = page({ storage: null });
    expect(blocked.shown()).toBe(true);
    blocked.button.click();
    expect(blocked.shown()).toBe(false);
  });

  it("leads to the page's place in the app, else to our Google Play page", () => {
    for (const place of ["", "radio-gosen", "story/cantec-nou"]) {
      expect(appBarHref(place).split("#")[0]).toBe(`intent://${place}`);
      expect(appBarHref(place)).toContain(";scheme=radiocrestin;package=com.radiocrestin.radio_crestin;S.browser_fallback_url=https%3A%2F%2Fplay.google.com");
    }
  });
});

describe("another station or story chosen without loading a page", () => {
  it("moves both offers to it, also back to the one the page was loaded with", () => {
    const shown = page({ place: "radio-gosen" });
    for (const place of ["radio-eldad", "radio-gosen", "", "story/cantec-nou"]) {
      setAppPlace(place);
      expect(shown.link.value).toBe(appBarHref(place));
      expect(shown.tag.value).toBe(appleBannerContent(place));
    }
  });
});
