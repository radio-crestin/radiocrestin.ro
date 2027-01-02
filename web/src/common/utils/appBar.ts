// The offer of our app at the top of every page: on iPhone and iPad Apple's own banner (a meta tag Safari reads), on
// Android, which has no such tag, a bar of ours that looks and works the same (layouts/AndroidAppBar.astro).
// `place` is what both open in the app: a station's slug, "story/<slug>", or "" for the app itself.
import { IOS_APP_ID } from "@/constants/constants";
import { appLink } from "@/utils/appLink";

/** `content` of <meta name="apple-itunes-app">: the banner's Open button hands `app-argument` to the app. */
export const appleBannerContent = (place: string): string =>
  `app-id=${IOS_APP_ID}${place ? `, app-argument=radiocrestin://${place}` : ""}`;

/** Where the Android bar's button leads: the app, else Google Play. */
export const appBarHref = (place: string): string => appLink(place, "android", "app_bar").href;

/**
 * Keeps both on what the page shows now: choosing another station, or a story that arrives later, loads no page.
 * (Safari may still open the place it read when the page loaded.)
 */
export const setAppPlace = (place: string): void => {
  document.querySelector('meta[name="apple-itunes-app"]')?.setAttribute("content", appleBannerContent(place));
  document.querySelector("#app-bar a")?.setAttribute("href", appBarHref(place));
};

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

/** Right after the bar: its close button. */
export function wireAppBar() {
  const hide = () => document.documentElement.removeAttribute("data-app-bar");
  document.querySelector("#app-bar button")!.addEventListener("click", () => {
    hide();
    try {
      localStorage.setItem("app-bar-closed", "1");
    } catch {
      // See showAppBar.
    }
  });
  // Back brings an earlier page as it was left, with the bar that was closed since.
  window.addEventListener("pageshow", (event) => {
    try {
      if (event.persisted && localStorage.getItem("app-bar-closed")) hide();
    } catch {
      // See showAppBar.
    }
  });
}

export const inlineCall = (fn: () => void): string => `(${fn})()`;
