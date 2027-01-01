// Shapes of GET /announcements/ (see the shared announcements SPEC).

export type RotationMode = "fixed" | "rotate" | "random";

export type ActionType =
  | "external"
  | "in_app_browser"
  | "android_intent"
  | "page"
  | "station"
  | "form"
  | "share"
  | "none";

export type ButtonStyle = "filled" | "outline" | "text" | "hidden";

export type Placement = "home" | "station";

/** What was tapped for a `clicked` event: the whole card, its button or a link in its description. */
export type ClickTarget = "card" | "button" | "link";

/** What the waits (show_after, show_again_after) count. */
export type CountOn = "visits" | "impressions" | "playbacks";

/** Which clicks count toward hide_after_clicks. */
export type HideClickTarget = "main" | "any";

export type AnnouncementEventType =
  | "impression"
  | "clicked"
  | "dismissed"
  | "page_viewed"
  | "push_opened"
  | "video_play";

// Absent values are omitted by the API (never null), so every field but `type` is optional.
export interface IAnnouncementAction {
  type: ActionType;
  url?: string | null;
  web_target?: "new_tab" | "same_tab" | null;
  android_intent_uri?: string | null;
  fallback_url?: string | null;
  station_slug?: string | null;
  /** For `form`: the form to open in the form dialog. */
  form_slug?: string | null;
  /** For `share`: the text shared with `url` (absent: the website's own). */
  share_text?: string | null;
}

export interface IAnnouncementButton {
  /** website: the icon's SVG markup, added at build time */
  icon_svg?: string;
  label: string;
  style: ButtonStyle;
  /** Absent when not set by the admin: the client's theme colour applies. */
  color?: string;
  text_color?: string;
  icon: string;
  action: IAnnouncementAction;
}

export interface IAnnouncementPage {
  title: string;
  cover_image_url?: string | null;
  /** Sanitized server-side; only in GET /announcements/<slug>/. */
  html?: string;
}

export interface IAnnouncementCategory {
  slug: string;
  name: string;
  /** Absent when not set by the admin: the client's theme colour applies. */
  color?: string;
  text_color?: string;
}

/** Targeting the client evaluates (the list itself is the same for everyone and CDN-cached). */
export interface IAnnouncementFilters {
  platforms?: string[];
  countries_include?: string[];
  countries_exclude?: string[];
  locales?: string[];
}

export type IconSize = "small" | "medium" | "large";

// Optional blocks may be absent instead of null: the backend keeps the payload small.
export interface IAnnouncement {
  slug: string;
  /** The admin's drag-and-drop order (ascending); the API already sends items in this order. */
  position?: number;
  placement?: Placement;
  station_slugs?: string[];
  category?: IAnnouncementCategory;
  icon?: {
    name?: string | null;
    url?: string | null;
    /** small 40, medium 52 (default), large 72 px (SPEC "Layout v2") */
    size?: IconSize | null;
    /** website: added at build time */
    svg?: string;
  } | null;
  title: string;
  /** Sanitized server-side (strong, em, a, br). */
  body_html?: string;
  /** The app renders this; the website uses body_html. */
  body_markdown?: string;
  button?: IAnnouncementButton | null;
  page?: IAnnouncementPage | null;
  dismissible?: boolean;
  starts_at?: string | null;
  ends_at?: string | null;
  hide_after_seconds?: number | null;
  max_impressions?: number | null;
  /**
   * Hide rules per device (backend/docs/announcement-hide-rules.md); absent = not set.
   * Hide it once clicked this many times (clicks counted per hide_click_target)…
   */
  hide_after_clicks?: number | null;
  /** …then show it this many more times before hiding it (absent: hide right at the click). */
  impressions_after_click?: number | null;
  /** Which clicks count: "main" (default) the button or the card, "any" also links in the description. */
  hide_click_target?: HideClickTarget | null;
  /**
   * What the waits (show_after, show_again_after) count on the device: "visits" (default) page
   * loads where announcements load, "impressions" other announcements seen, "playbacks" station
   * playbacks (only of count_station_slugs when set).
   */
  count_on?: CountOn | null;
  count_station_slugs?: string[] | null;
  /** Wait this many count_on events before its first showing. */
  show_after?: number | null;
  /**
   * Show it again (only together): after max_impressions or the click rules hid it, it comes back
   * this many times, each after show_again_after count_on events hidden. Never after closing.
   */
  show_again_times?: number | null;
  show_again_after?: number | null;
  filters?: IAnnouncementFilters | null;
}

export interface IAnnouncementSettings {
  rotation_mode: RotationMode;
  max_per_load?: number;
  /** Seconds between automatic moves to the next announcement; 0 or absent = off. */
  autoplay_seconds?: number;
}

export interface IAnnouncementsResponse {
  settings: IAnnouncementSettings;
  announcements: IAnnouncement[];
}

/** The list fetched at build time and rendered into the HTML. */
export interface IAnnouncementsSnapshot extends IAnnouncementsResponse {
  /** When the build fetched it (ms); a newer stored feed can only remove items from it. */
  built_at: number;
  /** The station page it was built for; its own announcements lead the card there (stationFirst). */
  station_slug?: string;
  /** How many of `announcements`, from the first, are that station's own. */
  lead_count?: number;
}

export interface IAnnouncementEvent {
  slug: string;
  type: AnnouncementEventType;
  position: number;
  target: ClickTarget | null;
  placement: Placement;
  station_slug: string | null;
  /** For video_play (an embed opened on YouTube): "youtube" and the embed kind. */
  provider?: string;
  kind?: string;
  at: string;
}
