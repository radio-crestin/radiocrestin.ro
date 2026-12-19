import { ANDROID_PACKAGE, getAndroidStoreLink, getIOSStoreLink } from "@/constants/constants";

export type Platform = "android" | "ios" | "other";

export interface AppLink {
  href: string;
  /** Where to go when the app did not open; null when `href` falls back by itself. */
  storeFallback: string | null;
}

const DOWNLOAD_PAGE = "/descarca-aplicatia-radio-crestin/";

/** The phone this page runs on; iPadOS passes for a Mac, so touch tells them apart. */
export const platformOf = (userAgent: string, maxTouchPoints = 0): Platform => {
  if (/android/i.test(userAgent)) return "android";
  if (/iphone|ipad|ipod/i.test(userAgent)) return "ios";
  if (/macintosh/i.test(userAgent) && maxTouchPoints > 1) return "ios";
  return "other";
};

/**
 * The link that opens the station in the app (`radiocrestin://<slug>`, as
 * the widgets and NFC tags do). Android's intent link goes to Google Play by
 * itself without the app; iOS has no such fallback, so the page sends the
 * listener to the App Store when it is still showing after a moment. A
 * computer gets the download page.
 */
export const appLink = (stationSlug: string, platform: Platform, source = "song_share"): AppLink => {
  if (platform === "android") {
    const fallback = encodeURIComponent(getAndroidStoreLink(source));
    return {
      href: `intent://${stationSlug}#Intent;scheme=radiocrestin;package=${ANDROID_PACKAGE};S.browser_fallback_url=${fallback};end`,
      storeFallback: null,
    };
  }
  if (platform === "ios") {
    return { href: `radiocrestin://${stationSlug}`, storeFallback: getIOSStoreLink(source) };
  }
  return { href: DOWNLOAD_PAGE, storeFallback: null };
};
