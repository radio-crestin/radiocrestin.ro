import { create } from "zustand";
import { PLAYBACK_STATE } from "@/models/enum";
import type { ISong } from "@/models/Station";

// HLS streams play 2 minutes behind the live edge so metadata can be
// fetched with the matching timestamp (same approach as the mobile app).
export const HLS_OFFSET_SECONDS = 120;

/**
 * The song the listener hears on hls.js playback, from the song changes the
 * playlist announces (EXT-X-RC-METADATA-CHANGED / EXT-X-DATERANGE) matched
 * against the PDT of the playhead.
 */
export interface IHlsNowPlaying {
  stationId: number;
  stationSlug: string;
  /** When the audible song started: its playlist boundary (epoch ms). */
  startedAt: number;
  /** From the playlist's song hint, or the history API once resolved; null
   *  until known. */
  song: ISong | null;
}

/** What stopped the playback; `stopped_by` in PostHog's `listening_stopped`. */
export type StoppedBy =
  /** The listener, on the page: a pause button or the space bar. */
  | "listener"
  /** The lock screen, headphones or media keys. */
  | "media_controls"
  /** The browser or the phone: a call, another app's sound, headphones pulled out, a play it refused. */
  | "browser"
  /** The player gave up on the station. */
  | "error"
  /** The stream moved to a window of its own (plain http). */
  | "own_window";

interface IPlaybackStateStore {
  playbackState: PLAYBACK_STATE;
  /** What stopped the playback last. */
  stoppedBy: StoppedBy;
  hasError: boolean;
  /** Whether HLS is the active stream type (enables offset-based metadata). */
  hlsActive: boolean;
  /**
   * Unix timestamp (seconds) of the audio currently being played, derived
   * from the HLS segment's EXT-X-PROGRAM-DATE-TIME. Updated on every
   * FRAG_CHANGED event. Null when not playing HLS.
   */
  hlsPlaybackTimestamp: number | null;
  /** Null when not playing through hls.js or the playlist has no song tags. */
  hlsNowPlaying: IHlsNowPlaying | null;
  /** `stoppedBy` matters only for STOPPED. */
  setPlaybackState: (state: PLAYBACK_STATE, stoppedBy?: StoppedBy) => void;
  setHasError: (hasError: boolean) => void;
  setHlsActive: (active: boolean) => void;
  setHlsPlaybackTimestamp: (ts: number | null) => void;
  setHlsNowPlaying: (nowPlaying: IHlsNowPlaying | null) => void;
}

const usePlaybackState = create<IPlaybackStateStore>((set) => ({
  playbackState: PLAYBACK_STATE.STOPPED,
  stoppedBy: "listener",
  hasError: false,
  hlsActive: false,
  hlsPlaybackTimestamp: null,
  hlsNowPlaying: null,
  setPlaybackState: (playbackState, stoppedBy = "listener") =>
    set((current) => {
      if (playbackState !== PLAYBACK_STATE.STOPPED) return { playbackState };
      // One stop can arrive twice (the audio element's own pause event
      // follows the listener's): the first says what stopped it
      return current.playbackState === PLAYBACK_STATE.STOPPED ? current : { playbackState, stoppedBy };
    }),
  setHasError: (hasError) => set({ hasError }),
  setHlsActive: (hlsActive) => set({ hlsActive }),
  setHlsPlaybackTimestamp: (hlsPlaybackTimestamp) => set({ hlsPlaybackTimestamp }),
  setHlsNowPlaying: (hlsNowPlaying) => set({ hlsNowPlaying }),
}));

export default usePlaybackState;
