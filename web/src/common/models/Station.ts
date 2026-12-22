export interface IReview {
  id: number;
  station_id: number;
  stars: number;
  message: string;
  user_identifier?: string;
  created_at: string;
  updated_at: string;
  verified?: boolean;
  /** The station's public reply, plain text with its newlines; null without one or when staff hid it. */
  station_reply?: string | null;
  /** When the reply was written or last edited (ISO 8601). */
  station_reply_at?: string | null;
}

export interface IReviewsStats {
  number_of_reviews: number;
  average_rating: number;
}

export interface IStationGroup {
  id: number;
  name: string;
  order: number;
  slug: string;
  station_to_station_groups: {
    station_id: number;
    order: number;
  }[];
}

// Client code must treat station objects as IMMUTABLE: StationCard is
// memoized by station reference, so mutating one in place (instead of
// producing a new object) freezes that card's UI on screen.
export interface IStation {
  id: number;
  slug: string;
  /** Where the station shows (web, ios, android, apple_tv…); the website shows it only with "web". */
  platforms?: string[];
  order: number;
  title: string;
  website: string;
  email: string;
  stream_url: string;
  proxy_stream_url: string;
  hls_stream_url: string;
  // Loudness correction in dB (-20..+20). Baked into the HLS stream; the
  // player applies it to direct streams (utils/streamGain.ts). Missing on
  // older API responses and the fallback data: treated as 0.
  audio_gain_db?: number;
  thumbnail_url: string;
  total_listeners: number;
  radio_crestin_listeners: number;
  description: string;
  description_action_title: string;
  description_link: string;
  feature_latest_post: boolean;
  facebook_page_id: string;
  /** The station's public phone and WhatsApp, as it wrote them; optional (empty or absent). */
  phone?: string;
  whatsapp?: string;
  posts: IPost[];
  uptime: IUptime;
  now_playing: INowPlaying;
  reviews_stats: IReviewsStats;
  is_favorite: boolean;
  station_streams: IStationStreams[];
}

export interface IStationStreams {
  type: "HLS" | "proxied_stream" | "direct_stream";
  stream_url: string;
  order?: number;
}

export interface IPost {
  id: number;
  title: string;
  description: string;
  link: string;
  published: string;
}

export interface IUptime {
  is_up: boolean;
  latency_ms: number;
  timestamp: string;
}

export interface INowPlaying {
  id: number;
  timestamp: string;
  song: ISong;
}

export interface ISong {
  id: number;
  name: string;
  thumbnail_url: string | null;
  artist: IArtist;
  /** The song's own YouTube video; absent or null when the API knows none. */
  youtube_url?: string | null;
}

export interface IArtist {
  id: number;
  name: string;
  thumbnail_url: string | null;
}
