// The offer of our app at the top of every page: on iPhone and iPad Apple's own banner (a meta tag Safari reads), on
// Android, which has no such tag, a bar of ours that looks and works the same (layouts/AndroidAppBar.astro).
// `place` is what both open in the app: a station's slug, "story/<slug>", or "" for the app itself.
import { IOS_APP_ID } from "@/constants/constants";

/** `content` of <meta name="apple-itunes-app">: the banner's Open button hands `app-argument` to the app. */
export const appleBannerContent = (place: string): string =>
  `app-id=${IOS_APP_ID}${place ? `, app-argument=radiocrestin://${place}` : ""}`;

// Both functions below are written into the page as text (`inlineCall`), so they use nothing from outside themselves.

/** In <head>, before first paint, so the page never jumps: marks <html> when the bar is to be shown. */
export function showAppBar() {
  if (!/android/i.test(navigator.userAgent)) return;
  // The website added to the home screen is an app already.
  if (matchMedia("(display-mode: standalone)").matches) return;
  try {
    if (localStorage.getItem("app-bar-closed")) return;
  } catch {
    // No storage: the bar shows, and closing it lasts for this page.
  }
  document.documentElement.setAttribute("data-app-bar", "");
}

/** Right after the bar: its close button, and its link kept on what the page shows now. */
export function wireAppBar() {
  const bar = document.getElementById("app-bar")!;
  const link = bar.querySelector("a")!;
  const loadedPath = location.pathname;
  bar.querySelector("button")!.addEventListener("click", () => {
    document.documentElement.removeAttribute("data-app-bar");
    try {
      localStorage.setItem("app-bar-closed", "1");
    } catch {
      // See showAppBar.
    }
  });
  link.addEventListener("click", () => {
    // Choosing another station or story changes the address without loading a page.
    if (location.pathname === loadedPath) return;
    const [first = "", second = ""] = location.pathname.split("/").filter(Boolean);
    const place = first === "story" ? `story/${second}` : first;
    link.href = link.href.replace(/^intent:\/\/[^#]*/, `intent://${place}`);
  });
}

export const inlineCall = (fn: () => void): string => `(${fn})()`;
