import { afterEach, describe, expect, it, vi } from "vitest";
import { appleBannerContent, inlineCall, showAppBar, wireAppBar } from "./appBar";
import { appLink } from "./appLink";

const astroFiles = import.meta.glob<string>("/src/**/*.astro", { query: "?raw", import: "default", eager: true });
const ANDROID = "Mozilla/5.0 (Linux; Android 15; Pixel 8) AppleWebKit/537.36 Chrome/143.0.0.0 Mobile Safari/537.36";
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1";
const COMPUTER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/143.0.0.0 Safari/537.36";

/** A page with the bar, as far as the two inline scripts see it. They run from their text, as in the page. */
function page({ userAgent = ANDROID, path = "/", place = "", standalone = false, storage = new Map<string, string>() as Map<string, string> | null } = {}) {
  const attributes = new Set<string>();
  const button = { click: () => {}, addEventListener: (_: string, fn: () => void) => { button.click = fn; } };
  const link = { href: appLink(place, "android", "app_bar").href, click: () => {}, addEventListener: (_: string, fn: () => void) => { link.click = fn; } };
  const store = () => {
    if (!storage) throw new Error("storage is blocked");
    return storage;
  };
  const location = { pathname: path };
  vi.stubGlobal("navigator", { userAgent });
  vi.stubGlobal("matchMedia", () => ({ matches: standalone }));
  vi.stubGlobal("localStorage", { getItem: (k: string) => store().get(k) ?? null, setItem: (k: string, v: string) => store().set(k, v) });
  vi.stubGlobal("location", location);
  vi.stubGlobal("document", {
    documentElement: { setAttribute: (name: string) => attributes.add(name), removeAttribute: (name: string) => attributes.delete(name) },
    getElementById: () => ({ querySelector: (tag: string) => (tag === "a" ? link : button) }),
  });
  (0, eval)(inlineCall(showAppBar));
  (0, eval)(inlineCall(wireAppBar));
  return { shown: () => attributes.has("data-app-bar"), button, link, location };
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

  it("shows and closes where the browser blocks storage", () => {
    const blocked = page({ storage: null });
    expect(blocked.shown()).toBe(true);
    blocked.button.click();
    expect(blocked.shown()).toBe(false);
  });

  it("opens what the page shows, also after another station or story was chosen", () => {
    const opens = (bar: ReturnType<typeof page>, path?: string) => {
      if (path) bar.location.pathname = path;
      bar.link.click();
      expect(bar.link.href).toContain(";package=com.radiocrestin.radio_crestin;S.browser_fallback_url=https%3A%2F%2Fplay.google.com");
      return bar.link.href.split("#")[0];
    };
    expect(opens(page())).toBe("intent://");
    expect(opens(page({ path: "/contact/" }))).toBe("intent://");
    expect(opens(page({ path: "/radio-gosen/reviews/", place: "radio-gosen" }))).toBe("intent://radio-gosen");
    const home = page();
    expect(opens(home, "/radio-gosen/")).toBe("intent://radio-gosen");
    expect(opens(home, "/radio-vocea-evangheliei/")).toBe("intent://radio-vocea-evangheliei");
    expect(opens(page({ path: "/story/" }), "/story/cantec-nou/")).toBe("intent://story/cantec-nou");
  });

  it("goes back to the app's home when the page does", () => {
    const bar = page({ path: "/radio-gosen/", place: "radio-gosen" });
    bar.location.pathname = "/";
    bar.link.click();
    expect(bar.link.href).toMatch(/^intent:\/\/#Intent/);
  });
});
