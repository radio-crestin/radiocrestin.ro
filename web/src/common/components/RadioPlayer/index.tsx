"use client";

import React, { useContext, useEffect, useRef, useState } from "react";
import { StationAnnouncementsBell } from "@/components/Announcements";
import { reportPlayback } from "@/components/Announcements/playbacks";
import type HlsType from "hls.js";
import type { HlsConfig } from "hls.js";

let HlsModule: typeof import("hls.js") | null = null;
const getHls = async () => {
  if (!HlsModule) {
    HlsModule = await import("hls.js");
  }
  return HlsModule.default;
};
import useSpaceBarPress from "@/hooks/useSpaceBarPress";
import useSwapTransition from "@/hooks/useSwapTransition";
import { Loading } from "@/icons/Loading";
import { CONSTANTS, SHARE_URL } from "@/constants/constants";
import styles from "./styles.module.scss";
import { Context } from "@/context/ContextProvider";
import usePlayer from "@/store/usePlayer";
import usePlaybackState, { HLS_OFFSET_SECONDS } from "@/store/usePlaybackState";
import { PLAYBACK_STATE } from "@/models/enum";
import { toast } from "react-toastify";
import Heart from "@/icons/Heart";
import useFavourite from "@/store/useFavourite";
import { getUserId, trackShareCompleted, trackStationOpened, trackStationUnreachable } from "@/utils/events";
import { startListeningSession, type ListeningSession } from "@/utils/listeningSession";
import { reportPlaybackError } from "@/utils/playbackErrors";
import { withShareUtm } from "@/utils/trafficSource";
import type { IStationStreams } from "@/models/Station";
import OfflineStatus from "@/components/OfflineStatus";
import HeadphoneIcon from "@/icons/Headphone";
import { getStationSongHistoryWithRetry } from "@/services/getStations";
import type { ISongHistoryItem } from "@/services/getStations";
import { canAutoplayAudio } from "@/utils/autoplay";
import usePlayCount from "@/store/usePlayCount";
import { useRefreshStations } from "@/hooks/useUpdateStationsMetadata";
import { getValidImageUrl, roPlural, stepImageFallback } from "@/utils";
import { songYoutubeLink } from "@/utils/songShare";
import { HlsSongTimeline, parseSongBoundaries, songFromHint } from "@/utils/hlsSongTimeline";
import { hlsStartVariantUrl, isHlsStartVariantUrl } from "@/utils/hlsStartVariant";
import type { ISongBoundary } from "@/utils/hlsSongTimeline";
import { NO_GAIN, elementVolume, normalizeGainDb, planStreamGain, wantsBoost } from "@/utils/streamGain";
import type { GainPlan } from "@/utils/streamGain";
import {
  boostSupported,
  installContextUnlock,
  isRouted,
  knownNoCors,
  markContextFailed,
  markNoCors,
  prepareBoostContext,
  releaseElement,
  routeElement,
  setBoost,
  whenContextRunning,
} from "@/utils/audioBoost";
import { getAdjacentStation } from "@/utils/stationQueue";
import {
  HLS_FREE_RECOVERY_BUFFER_S,
  MAX_TRIES,
  RETRY_REFILL_SOUND_S,
  STREAM_TYPE,
  createSoundMeter,
  firstStreamType,
  hlsAnswerIsMaintenance,
  hlsErrorAction,
  nextStreamType,
  streamTypeToPlay,
  waitBeforeNextTry,
  type PickedStream,
} from "@/utils/playerStreams";
import MaintenanceNotice from "@/components/MaintenanceNotice";
import {
  needsOwnWindow,
  openStationWindowInGesture,
  openStreamWindow,
  ownWindowStreamUrl,
  openedJustNow,
} from "@/utils/httpStreamPopup";
import SkipPreviousIcon from "@/icons/SkipPrevious";
import SkipNextIcon from "@/icons/SkipNext";

const streamTypesOf = (station: { station_streams?: IStationStreams[] }) =>
  (station.station_streams ?? []).map((stream) => stream.type);

// No silent audio hack needed — we keep the HLS instance alive on pause
// (with hls.stopLoad() to stop bandwidth) so the audio element stays
// connected to MediaSession and retains media key focus.

export default function RadioPlayer() {
  const { ctx, setCtx } = useContext(Context);
  // Per-field selectors, not whole-store destructuring: the playback store
  // also carries hlsPlaybackTimestamp, which ticks on every ~6s HLS fragment
  // — a whole-store subscription would re-render the entire player for hours.
  // Setters are identity-stable, so selecting them never triggers a render.
  const playerVolume = usePlayer((s) => s.playerVolume);
  const setPlayerVolume = usePlayer((s) => s.setPlayerVolume);
  const playbackState = usePlaybackState((s) => s.playbackState);
  const setPlaybackState = usePlaybackState((s) => s.setPlaybackState);
  const setHasError = usePlaybackState((s) => s.setHasError);
  const setHlsActive = usePlaybackState((s) => s.setHlsActive);
  const setHlsPlaybackTimestamp = usePlaybackState((s) => s.setHlsPlaybackTimestamp);
  const setHlsNowPlaying = usePlaybackState((s) => s.setHlsNowPlaying);
  const station = ctx.selectedStation;
  // stepStation also runs from MediaSession handlers registered in a
  // [station]-keyed effect — those closures read ctx through this ref so a
  // 10s metadata poll between registrations never leaves them stale.
  const ctxRef = useRef(ctx);
  ctxRef.current = ctx;
  // The API says the servers are in maintenance: streams still play (HLS
  // skipped), what only the API knows is hidden.
  const inMaintenance = !!ctx.maintenance;
  const isInMaintenance = () => !!ctxRef.current.maintenance;
  const retriesRef = useRef(MAX_TRIES);
  // Sound since the last failure: enough of it gives the retries back
  const [soundMeter] = useState(createSoundMeter);
  // The current load failed and the next one is on its way. One failure can
  // arrive as several events (a direct stream's error event and its rejected
  // play()); only the first may report it and spend a retry.
  const loadFailedRef = useRef(false);
  // When the current load started, and the timer of the next one after a failure
  const loadStartedAtRef = useRef(0);
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cancelRetry = () => {
    if (retryTimerRef.current) clearTimeout(retryTimerRef.current);
    retryTimerRef.current = null;
  };
  const [streamState, setStreamState] = useState<(PickedStream & { slug: string }) | null>(null);
  const selectStream = (type: STREAM_TYPE | null) => {
    setStreamState(type ? { type, slug: station.slug, maintenance: isInMaintenance() } : null);
    setHlsActive(type === STREAM_TYPE.HLS);
  };
  const streamStateRef = useRef(streamState);
  streamStateRef.current = streamState;
  /** The stream a play starts with. */
  const streamTypeForPlay = (): STREAM_TYPE | null => {
    const current = streamStateRef.current;
    const picked = current?.slug === station.slug ? current : null;
    return streamTypeToPlay(streamTypesOf(station), picked, isInMaintenance());
  };
  // A plain-http stream the browser would not open in its own window: the
  // player shows a button that opens it (a click always may).
  const [blockedStream, setBlockedStream] = useState<{ slug: string; url: string } | null>(null);
  /** Opens the window of the plain-http stream a play starts with, if it has one. */
  const openWindowForPlay = () => {
    if (typeof window === "undefined" || openedJustNow(station.slug)) return;
    const url = ownWindowStreamUrl(station, streamTypeForPlay(), window.location.protocol);
    if (url) openStreamWindow(station.slug, url);
  };
  const openWindowForPlayRef = useRef(openWindowForPlay);
  openWindowForPlayRef.current = openWindowForPlay;
  // Play pressed (player, hero button, space bar): the window must open
  // inside that gesture, so it opens synchronously in the store update the
  // handler makes, not in the effects that follow it.
  useEffect(
    () =>
      usePlaybackState.subscribe((state, previous) => {
        if (state.playbackState === PLAYBACK_STATE.STARTED && previous.playbackState !== PLAYBACK_STATE.STARTED) {
          openWindowForPlayRef.current();
        }
      }),
    [],
  );
  const streamType = streamState?.slug === station.slug ? streamState?.type ?? null : null;
  const favouriteItems = useFavourite((s) => s.favouriteItems);
  const toggleFavourite = useFavourite((s) => s.toggleFavourite);
  const incrementPlayCount = usePlayCount((s) => s.incrementPlayCount);
  /** The station whose playback was reported (reportPlayback); null once stopped. */
  const playbackReportedRef = useRef<string | null>(null);
  const { refreshStations } = useRefreshStations();
  const [isFavorite, setIsFavorite] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [history, setHistory] = useState<ISongHistoryItem[] | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  // Bumped by the button that asks again after a failed load
  const [historyAttempt, setHistoryAttempt] = useState(0);
  const playerContainerRef = useRef<HTMLDivElement>(null);
  // Mobile song ticker: scrolls only when the text overflows its container.
  const tickerRef = useRef<HTMLDivElement>(null);
  const [tickerMarquee, setTickerMarquee] = useState(false);
  const [tickerDuration, setTickerDuration] = useState(16);
  const tickerWidthRef = useRef(0);
  // Slug of the station that was preselected without a user gesture (page-load
  // deep link or category default); its stream is not loaded until the autoplay
  // probe allows it or the user actually presses play.
  const autoSelectedNoLoadRef = useRef<string | null>(null);
  const hlsInstanceRef = useRef<HlsType | null>(null);
  const isPausedRef = useRef(false); // true = HLS paused with stopLoad(), resumable
  const retryMechanismRef = useRef<() => void>(() => {});
  const hlsTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const hlsRecoveryRef = useRef(0);
  const cleanupRef = useRef<(() => void) | null>(null);
  const isDestroyingRef = useRef(false);
  // Song changes announced by the current station's playlist. Outlives the
  // hls instance (every resume creates a new one) so hints seen at the live
  // edge before a pause are still known when the audio reaches them.
  const songTimelineRef = useRef<{ slug: string; timeline: HlsSongTimeline } | null>(null);
  // Stations whose 2-minute start variant (index-2m.m3u8) 404'd this session:
  // they load index.m3u8 instead.
  const noStartVariantSlugsRef = useRef<Set<string>>(new Set());
  const [loadKey, setLoadKey] = useState(0);
  // Remounts the <audio> element: an element routed through Web Audio for a
  // boosted stream can't be un-routed (see audioBoost.ts), so every other
  // source plays on a fresh one.
  const [audioKey, setAudioKey] = useState(0);
  // The station gain applied to the current source (streamGain.ts).
  const gainPlanRef = useRef<GainPlan>(NO_GAIN);
  // URL of the current load when it is boosted (crossOrigin + Web Audio).
  const boostedUrlRef = useRef<string | null>(null);
  const prevLoadKeyRef = useRef(0);
  const listeningRef = useRef<ListeningSession | null>(null);
  // true = playback was interrupted by a network loss and should auto-resume
  // as soon as the connection is back. Cleared on user stop / successful play.
  const waitingForNetworkRef = useRef(false);
  const onlineRestartTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearHlsTimeout = () => {
    if (hlsTimeoutRef.current) {
      clearTimeout(hlsTimeoutRef.current);
      hlsTimeoutRef.current = null;
    }
  };

  // Central cleanup: destroys current HLS instance or cancels non-HLS audio download,
  // clears timeouts and listeners.
  // Suppresses spurious onPause events fired by hls.destroy() → media.load().
  // `element`: the <audio> the load used. After a remount (audioKey) the id
  // already names the new element, while the old one would play on.
  const destroyCurrentStream = (element?: HTMLAudioElement) => {
    isDestroyingRef.current = true;
    clearHlsTimeout();
    // Null the ref BEFORE destroy — hls.destroy() fires synchronous events,
    // and HLS callbacks guard with `hls !== hlsInstanceRef.current`.
    // If the ref still points to the instance, those guards would not suppress callbacks.
    if (cleanupRef.current) {
      const cleanup = cleanupRef.current;
      cleanupRef.current = null;
      hlsInstanceRef.current = null;
      cleanup();
    } else if (hlsInstanceRef.current) {
      const hls = hlsInstanceRef.current;
      hlsInstanceRef.current = null;
      hls.destroy();
    } else {
      // Non-HLS stream (proxy/direct MP3): pause and cancel the pending download.
      // Without this, the old audio.src request continues and its events
      // (onPause, onError) can fire after isDestroyingRef resets, killing the
      // new station's stream.
      const audio = element ?? (document.getElementById("audioPlayer") as HTMLAudioElement);
      if (audio && audio.src) {
        audio.pause();
        audio.removeAttribute("src");
        audio.load();
      }
    }
    // Reset after macrotask — media.load() fires pause synchronously,
    // but some browsers may queue it. setTimeout ensures we cover both.
    setTimeout(() => { isDestroyingRef.current = false; }, 0);
  };

  const handlePlayError = (error: any, context: string) => {
    // Autoplay blocked: nothing will ever start this stream, so show the play
    // button. Must run before the destroy guard — play() rejects a microtask
    // before isDestroyingRef resets (macrotask), and swallowing the rejection
    // would strand the spinner on BUFFERING with no event left to clear it.
    if (error.name === 'NotAllowedError') {
      setPlaybackState(PLAYBACK_STATE.STOPPED, "browser");
      return;
    }
    // Ignore errors from intentional cancellation (station switch or user pause)
    if (error.name === 'AbortError' || isDestroyingRef.current || loadFailedRef.current) return;
    reportPlaybackError(error, `${context} - station: ${station.title}`);
    retryMechanism();
  };

  // Streams driven by the bare <audio> element (MP3 proxy/direct, and native
  // HLS on iOS Safari) never reconnect on their own: when the socket dies
  // (network switch, brief offline) the element stalls silently, usually
  // without firing an error event. Poll currentTime and retry when it stops
  // advancing while we're supposed to be playing. hls.js streams are covered
  // by their own stuck-detection instead.
  const startStallWatchdog = (audio: HTMLAudioElement) => {
    let lastTime = -1;
    let stalledChecks = 0;
    const interval = setInterval(() => {
      // Background tabs throttle timers and may legitimately pause loading;
      // recovery happens on the next visible check.
      if (typeof document !== "undefined" && document.hidden) return;
      const { playbackState: current } = usePlaybackState.getState();
      if (current !== PLAYBACK_STATE.PLAYING && current !== PLAYBACK_STATE.BUFFERING) {
        lastTime = audio.currentTime;
        stalledChecks = 0;
        return;
      }
      if (audio.currentTime > lastTime) {
        lastTime = audio.currentTime;
        stalledChecks = 0;
        return;
      }
      stalledChecks++;
      if (stalledChecks >= 3) {
        stalledChecks = 0;
        lastTime = audio.currentTime;
        console.warn("[Player] Stream stalled with no playback progress, retrying");
        retryMechanismRef.current();
      }
    }, 3500);
    return () => clearInterval(interval);
  };

  // Determine best stream type + reset retries on station change
  useEffect(() => {
    trackStationOpened(station.slug, station.title, station.id);

    // End previous listening session if station changed while playing
    if (listeningRef.current && listeningRef.current.station.slug !== station.slug) {
      listeningRef.current.end("station_switch");
      listeningRef.current = null;
    }

    const audio = document.getElementById("audioPlayer") as HTMLAudioElement;
    if (audio) audio.volume = elementVolume(playerVolume, gainPlanRef.current);

    // While the API is in maintenance the HLS origin is too: start from the next stream
    selectStream(firstStreamType(streamTypesOf(station), isInMaintenance()));
    setBlockedStream(null);

    return () => {
      setStreamState(null);
      setHlsActive(false);
      setHlsPlaybackTimestamp(null);
      setHlsNowPlaying(null);
      cancelRetry();
      retriesRef.current = MAX_TRIES;
      isPausedRef.current = false;
      waitingForNetworkRef.current = false;
    };
  }, [station.slug]);

  useEffect(() => {
    setIsFavorite(favouriteItems.includes(station.slug));
  }, [favouriteItems, station.slug]);

  const nowSong = station?.now_playing?.song;
  const songText = nowSong?.name
    ? `${nowSong.name}${nowSong.artist?.name ? " · " + nowSong.artist.name : ""}`
    : "";
  const isStationUp = station.uptime?.is_up !== false;

  // "Now playing" menu actions
  const youtube = nowSong?.name
    ? songYoutubeLink(nowSong.name, nowSong.artist?.name || "", nowSong.youtube_url)
    : null;

  const openRecentSongs = () => {
    setMenuOpen(false);
    if (ctx.inPagePlayback) {
      setExpanded(true);
    } else {
      // Station pages: the SongHistory modal lives in the hero (Header) — ask it to open
      window.dispatchEvent(new Event("rc:open-song-history"));
    }
  };

  // Toggle on click only — the browser fires it just for a completed tap and
  // suppresses it when the gesture turns into a scroll, so a scroll that
  // starts on the row never opens/closes the menu. The handler lives on the
  // whole card (.radio_player) so its padding toggles too; the menu and the
  // expanded panel opt out via data-menu-ignore.
  const isRowControl = (target: EventTarget | null) =>
    !!(target as HTMLElement | null)?.closest?.(
      "button, input, a, [data-menu-ignore]",
    );

  const onRowClick = (e: React.MouseEvent) => {
    if (isRowControl(e.target)) return;
    const target = e.target as HTMLElement | null;
    // Desktop (precise pointer): only the station text block — the element
    // that also carries the role=button semantics — toggles the options;
    // the rest of the pill stays neutral. Cursor rules in SCSS mirror this.
    if (window.matchMedia?.("(min-width: 768px)").matches) {
      if (!target?.closest?.("[data-player-info]")) return;
      setMenuOpen((v) => !v);
      return;
    }
    // Mobile: closed, the whole card (padding included) opens it. While the
    // menu or the panel is open the card is in "menu mode": only a deliberate
    // tap on the player row or the chevron toggles — grazing the card padding
    // next to the open content must not act.
    if (
      (menuOpen || expanded) &&
      !target?.closest?.("[data-player-row], [data-player-handle]")
    ) {
      return;
    }
    setMenuOpen((v) => !v);
  };

  const shareStation = async () => {
    setMenuOpen(false);
    const url = `${SHARE_URL}/${station.slug}`;
    try {
      if (navigator.share) {
        await navigator.share({
          title: station.title,
          text: `Ascultă și tu ${station.title}`,
          url: withShareUtm(url, "native_share"),
        });
        // Sheet resolved = user picked a target — only then count the share
        trackShareCompleted(station.slug, station.title, "native", "player_menu", station.id);
      } else {
        await navigator.clipboard.writeText(withShareUtm(url, "copy_link"));
        trackShareCompleted(station.slug, station.title, "copy_link", "player_menu", station.id);
        toast.success("Link copiat");
      }
    } catch {
      // Share sheet dismissed — nothing to do
    }
  };

  // Two-phase song-line swap (mirrors the hero's now-playing handoff): the
  // rendered text trails the live data by one 170ms fade-out, then the new
  // song rises into place. Plays for the SSR'd → live handoff and song changes.
  const { shown: shownSongText, anim: songAnim } = useSwapTransition(songText);

  useEffect(() => {
    setTickerMarquee(false);
  }, [shownSongText, station.slug]);

  // Re-measure on resize: a line that fit can overflow after the window narrows
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | null = null;
    const onResize = () => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        // Ignore height-only resizes (iOS toolbar) — they'd restart the marquee
        const el = tickerRef.current;
        if (el && Math.abs(el.clientWidth - tickerWidthRef.current) <= 1) return;
        setTickerMarquee(false);
      }, 200);
    };
    window.addEventListener("resize", onResize);
    return () => {
      if (timer) clearTimeout(timer);
      window.removeEventListener("resize", onResize);
    };
  }, []);

  useEffect(() => {
    if (tickerMarquee) return;
    const el = tickerRef.current;
    if (!el || !shownSongText) return;
    tickerWidthRef.current = el.clientWidth;
    // Static (clipped with ellipsis) for reduced-motion users
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    if (el.scrollWidth > el.clientWidth + 1) {
      // ≈16px/s — calm enough to read along
      setTickerDuration(Math.max(18, Math.round(el.scrollWidth / 16)));
      setTickerMarquee(true);
    }
  }, [tickerMarquee, shownSongText]);

  // Load the recent-songs list for the expanded panel (category pages only)
  useEffect(() => {
    if (!expanded || inMaintenance) return;
    let cancelled = false;
    setHistoryLoading(true);
    setHistory(null);
    getStationSongHistoryWithRetry(station.slug, undefined, undefined, () => !cancelled)
      .then((response) => {
        // Null (failed) leaves the button that asks again
        if (cancelled || !response) return;
        const items = response.history
          .filter((item) => item.song?.name)
          .sort(
            (a, b) =>
              new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime(),
          )
          .slice(0, 12);
        setHistory(items);
      })
      .finally(() => {
        if (!cancelled) setHistoryLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [expanded, station.slug, inMaintenance, historyAttempt]);

  // While the menu/panel is open, a transparent backdrop shields the page:
  // an outside tap lands on it and only dismisses — it never activates the
  // station card / control underneath. Page scrolling still chains through
  // the backdrop, so a scroll behind the menu dismisses it here instead
  // (scrolls inside the player's own scrollers — the expanded history list —
  // don't count).
  useEffect(() => {
    if (!expanded && !menuOpen) return;
    const closeAll = () => {
      setExpanded(false);
      setMenuOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") closeAll();
    };
    const onScroll = (event: Event) => {
      if (
        playerContainerRef.current &&
        event.target instanceof Node &&
        playerContainerRef.current.contains(event.target)
      ) {
        return;
      }
      closeAll();
    };
    document.addEventListener("keydown", onKey);
    window.addEventListener("scroll", onScroll, { capture: true, passive: true });
    return () => {
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", onScroll, { capture: true });
    };
  }, [expanded, menuOpen]);

  // A station switch invalidates the open menu's context (song, favorite state)
  useEffect(() => {
    setMenuOpen(false);
  }, [station.slug]);

  useEffect(() => {
    const audio = document.getElementById("audioPlayer") as HTMLAudioElement;
    if (!audio) return;
    audio.volume = elementVolume(playerVolume, gainPlanRef.current);
  }, [playerVolume]);

  // Resumes a suspended AudioContext on the visitor's next gesture.
  useEffect(() => (boostSupported() ? installContextUnlock() : undefined), []);

  const applyGainPlan = (audio: HTMLAudioElement, plan: GainPlan) => {
    gainPlanRef.current = plan;
    audio.volume = elementVolume(usePlayer.getState().playerVolume, plan);
    setBoost(audio, plan.boost);
  };

  const isHttpMixedContent = (url: string) =>
    typeof window !== "undefined" && needsOwnWindow(url, window.location.protocol);

  // A plain-http stream plays in its own window. The click that started it
  // usually opened that window already (in its handler, see
  // openWindowForPlay); a blocked or too-late window leaves a button that
  // opens it, never silence.
  const openHttpStream = (streamUrl: string) => {
    const opened = openedJustNow(station.slug) || openStreamWindow(station.slug, streamUrl);
    setBlockedStream(opened ? null : { slug: station.slug, url: streamUrl });
    setPlaybackState(PLAYBACK_STATE.STOPPED, "own_window");
  };

  const getStreamUrl = (type: STREAM_TYPE | null) => {
    if (!type) return null;
    const stream = station.station_streams.find(
      (stream: IStationStreams) => stream.type === type,
    );
    if (!stream?.stream_url) return null;

    // Add session tracking (only on client side)
    const url = new URL(stream.stream_url);

    if (typeof window !== 'undefined') {
      url.searchParams.set('ref', window.location.hostname);
      url.searchParams.set('s', getUserId());
    }

    // HLS starts from the 2-minute variant: index.m3u8's near-live
    // EXT-X-START would override liveSyncDuration (see hlsStartVariant.ts)
    if (type === STREAM_TYPE.HLS && !noStartVariantSlugsRef.current.has(station.slug)) {
      return hlsStartVariantUrl(url.toString()) ?? url.toString();
    }

    return url.toString();
  };

  // Maximum seconds without a new fragment loaded before we consider HLS stuck
  // (e.g. transcoder restart producing a broken m3u8). After this, fall back.
  const HLS_STUCK_TIMEOUT_MS = 15_000;

  const HLS_CONFIG: Partial<HlsConfig> = {
    // Play 2 minutes behind the live edge so metadata (fetched with the
    // same offset) matches the audio the user actually hears.
    // Same approach as the mobile app's SeekModeManager. The start position
    // comes from the playlist's EXT-X-START (hls.js prefers it), hence the
    // index-2m.m3u8 variant in getStreamUrl; this drives later resyncs.
    liveSyncDuration: HLS_OFFSET_SECONDS,
    liveMaxLatencyDuration: HLS_OFFSET_SECONDS + 30,
    // Buffer everything up to the live edge (~115s at the 2-minute offset)
    // instead of the default 30s: when the origin stops answering for a
    // while (measured: ~20s hangs on every station at once) the buffer
    // drains instead of the audio cutting out.
    maxBufferLength: HLS_OFFSET_SECONDS,
    // Live radio never seeks backwards, but the default (Infinity) keeps
    // every played fragment in the SourceBuffer for the life of the hls
    // instance — multi-hour sessions accumulate it all as tab memory.
    backBufferLength: 90,
    // All policies: 3 retries with backoff. Handles transient 400s from
    // transcoder restarts producing new m3u8 playlists.
    manifestLoadPolicy: {
      default: {
        maxTimeToFirstByteMs: 3000,
        maxLoadTimeMs: 5000,
        timeoutRetry: { maxNumRetry: 3, retryDelayMs: 1000, maxRetryDelayMs: 3000 },
        errorRetry: { maxNumRetry: 3, retryDelayMs: 1000, maxRetryDelayMs: 3000 },
      },
    },
    playlistLoadPolicy: {
      default: {
        maxTimeToFirstByteMs: 3000,
        maxLoadTimeMs: 5000,
        timeoutRetry: { maxNumRetry: 3, retryDelayMs: 1000, maxRetryDelayMs: 3000 },
        errorRetry: { maxNumRetry: 3, retryDelayMs: 1000, maxRetryDelayMs: 3000 },
      },
    },
    fragLoadPolicy: {
      default: {
        maxTimeToFirstByteMs: 3000,
        maxLoadTimeMs: 8000,
        timeoutRetry: { maxNumRetry: 3, retryDelayMs: 1000, maxRetryDelayMs: 4000 },
        errorRetry: { maxNumRetry: 3, retryDelayMs: 1000, maxRetryDelayMs: 4000 },
      },
    },
  };

  // Returns a cleanup function that removes HLS listeners and timeouts
  const loadHLS = (
    hls_stream_url: string,
    audio: HTMLAudioElement,
    hls: HlsType,
    Hls: typeof HlsType,
  ): (() => void) => {
    let manifestParsed = false;
    let onCanPlayThrough: (() => void) | null = null;
    let stuckTimer: ReturnType<typeof setTimeout> | null = null;
    // audio.currentTime at the last observed progress event. Used as a positive
    // signal in the stuck-callback: if the audio element is making playback
    // progress, we are not stuck regardless of whether FRAG_LOADED fired.
    let lastSeenCurrentTime = 0;

    const clearStuckTimer = () => {
      if (stuckTimer) {
        clearTimeout(stuckTimer);
        stuckTimer = null;
      }
    };

    const checkStuck = () => {
      stuckTimer = null;
      if (hls !== hlsInstanceRef.current || isPausedRef.current) return;
      // Defense against the iOS-freeze race: the timer may have been scheduled
      // while visible, and the page was suspended before visibilitychange could
      // dispatch and clear it. When JS resumes, the queued setTimeout fires —
      // re-check the live visibility state and bail (visibilitychange will rearm).
      if (typeof document !== "undefined" && document.hidden) return;
      // Positive progress signal: audio element advancement is the ground truth.
      // If audio.currentTime advanced since the last reset, the stream is fine
      // even if FRAG_LOADED was throttled (mobile background, slow network).
      if (audio.currentTime > lastSeenCurrentTime + 0.1) {
        lastSeenCurrentTime = audio.currentTime;
        stuckTimer = setTimeout(checkStuck, HLS_STUCK_TIMEOUT_MS);
        return;
      }
      console.warn("[HLS] Stuck — no fragment loaded for", HLS_STUCK_TIMEOUT_MS, "ms, switching stream");
      reportPlaybackError(new Error(`HLS stuck timeout - station: ${station.title}`));
      retryMechanismRef.current();
    };

    const resetStuckTimer = () => {
      lastSeenCurrentTime = audio.currentTime;
      clearStuckTimer();
      // Mobile browsers throttle JS timers and network when the tab is hidden.
      // Skip arming until visible — visibilitychange will rearm with a fresh window.
      if (typeof document !== "undefined" && document.hidden) return;
      stuckTimer = setTimeout(checkStuck, HLS_STUCK_TIMEOUT_MS);
    };

    const onVisibilityChange = () => {
      if (hls !== hlsInstanceRef.current || isPausedRef.current) return;
      if (document.hidden) {
        clearStuckTimer();
      } else if (manifestParsed) {
        // Foreground again — give HLS a fresh window to load a fragment
        resetStuckTimer();
      }
    };
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibilityChange);
    }

    clearHlsTimeout();
    hlsRecoveryRef.current = 0;

    if (Hls.isSupported()) {
      hls.loadSource(hls_stream_url);
      hls.attachMedia(audio);
    } else if (audio.canPlayType("application/vnd.apple.mpegurl")) {
      audio.src = hls_stream_url;
    }

    // 3-second timeout: if HLS manifest isn't parsed, fall back to next stream type
    hlsTimeoutRef.current = setTimeout(() => {
      if (!manifestParsed && hls === hlsInstanceRef.current) {
        hlsTimeoutRef.current = null;
        retryMechanismRef.current();
      }
    }, 3000);

    hls.on(Hls.Events.AUDIO_TRACK_LOADING, function () {
      if (hls !== hlsInstanceRef.current) return;
      setPlaybackState(PLAYBACK_STATE.BUFFERING);
    });

    hls.on(Hls.Events.MANIFEST_PARSED, () => {
      if (hls !== hlsInstanceRef.current) return;
      manifestParsed = true;
      clearHlsTimeout();
      setPlaybackState(PLAYBACK_STATE.BUFFERING);
      // Start stuck detection — if no fragment loads within the timeout, bail
      resetStuckTimer();
      onCanPlayThrough = () => {
        onCanPlayThrough = null;
        if (isPausedRef.current) return;
        audio.play().catch(() => {
          setPlaybackState(PLAYBACK_STATE.STOPPED, "browser");
        });
      };
      audio.addEventListener("canplaythrough", onCanPlayThrough, { once: true });
    });

    // Each loaded fragment resets the stuck timer
    hls.on(Hls.Events.FRAG_LOADED, () => {
      if (hls !== hlsInstanceRef.current) return;
      resetStuckTimer();
    });

    // Track the actual playback timestamp from EXT-X-PROGRAM-DATE-TIME for
    // the 10s metadata poll. Use the END of the fragment as the query
    // timestamp so song boundaries that fall mid-fragment (or just after the
    // fragment's PDT, i.e. inside the same second) don't make the API return
    // the previous song.
    hls.on(Hls.Events.FRAG_CHANGED, (_event, data) => {
      if (hls !== hlsInstanceRef.current) return;
      const pdt = data.frag.programDateTime;
      if (pdt) {
        const fragMs = (data.frag.duration ?? 0) * 1000;
        const queryMs = pdt + Math.max(0, fragMs - 1);
        const epochSec = Math.floor(queryMs / 1000);
        setHlsPlaybackTimestamp(epochSec);
      }
    });

    // The song the listener hears, straight from the playlist: every reload
    // adds the song changes it announces (EXT-X-RC-METADATA-CHANGED,
    // EXT-X-DATERANGE), and the PDT of the playhead (hls.playingDate, server
    // wall clock like the boundaries) picks the one audible now. Checked on
    // every timeupdate, so the title flips when the audio does, not when the
    // change shows up at the live edge earlier.
    let timelineEntry = songTimelineRef.current;
    if (!timelineEntry || timelineEntry.slug !== station.slug) {
      timelineEntry = { slug: station.slug, timeline: new HlsSongTimeline() };
      songTimelineRef.current = timelineEntry;
    }
    const songTimeline = timelineEntry.timeline;
    let heardChange: ISongBoundary | null = null;
    const syncHeardSong = () => {
      // Before play() currentTime is still 0, which hls.js maps to the start
      // of the playlist window (minutes back) — only a playing element counts.
      if (hls !== hlsInstanceRef.current || audio.paused) return;
      const audible = hls.playingDate?.getTime();
      if (audible == null) return;
      const change = songTimeline.songChangeAt(audible);
      // Same object = same song and same hint (a hint upgrade replaces it).
      if (!change || change === heardChange) return;
      heardChange = change;
      setHlsNowPlaying({
        stationId: station.id,
        stationSlug: station.slug,
        startedAt: change.at,
        song: songFromHint(change.hint),
      });
    };
    hls.on(Hls.Events.LEVEL_LOADED, (_event, data) => {
      if (hls !== hlsInstanceRef.current) return;
      songTimeline.add(parseSongBoundaries(data.details.m3u8));
      syncHeardSong();
    });
    audio.addEventListener("timeupdate", syncHeardSong);

    let isRecovering = false;
    // Set once this instance hands over to another stream: later events of
    // the same failure must not hand over again (and skip a stream type).
    let handedOver = false;
    hls.on(Hls.Events.ERROR, function (event, data) {
      if (hls !== hlsInstanceRef.current || isRecovering || handedOver) return;
      const httpStatus = data.response?.code;
      const maintenance =
        data.type === Hls.ErrorTypes.NETWORK_ERROR && hlsAnswerIsMaintenance(data.networkDetails);
      const bufferedAhead = hls.mainForwardBufferInfo?.len ?? 0;
      const action = hlsErrorAction({
        type: data.type,
        details: data.details,
        fatal: data.fatal,
        httpStatus,
        manifestParsed,
        startVariant: isHlsStartVariantUrl(hls_stream_url),
        maintenance,
        recoveries: hlsRecoveryRef.current,
        bufferedAhead,
      });
      if (action === "ignore") return;
      clearHlsTimeout();

      const errorInfo = `HLS Fatal error - station: ${station.title}, type: ${data.type}, details: ${data.details}`;

      switch (action) {
        case "load-live-playlist":
          // The origin doesn't publish the start variant for this station (yet):
          // reload it from index.m3u8 instead of cycling to the next stream type
          console.warn(`[HLS] Start variant missing (HTTP 404), loading index.m3u8`);
          handedOver = true;
          noStartVariantSlugsRef.current.add(station.slug);
          setLoadKey((k) => k + 1);
          return;
        case "recover-media":
          hlsRecoveryRef.current++;
          soundMeter.restart();
          isRecovering = true;
          console.warn(`[HLS] Recovering media error (attempt ${hlsRecoveryRef.current}):`, data.details);
          hls.recoverMediaError();
          setTimeout(() => { isRecovering = false; }, 100);
          return;
        case "recover-network": {
          const freeRecovery = bufferedAhead > HLS_FREE_RECOVERY_BUFFER_S;
          if (!freeRecovery) hlsRecoveryRef.current++;
          soundMeter.restart();
          isRecovering = true;
          const attempt = freeRecovery
            ? `${Math.round(bufferedAhead)}s buffered`
            : `attempt ${hlsRecoveryRef.current}`;
          console.warn(`[HLS] Recovering network error (${attempt}, HTTP ${httpStatus}):`, data.details);
          hls.startLoad(-1);
          resetStuckTimer();
          setTimeout(() => { isRecovering = false; }, 100);
          return;
        }
        default:
          handedOver = true;
          if (maintenance) {
            // Planned, not a fault: nothing to report
            console.warn(`[HLS] Origin in maintenance (HTTP ${httpStatus}, ${data.details}), switching stream`);
          } else {
            console.warn(`[HLS] ${data.details} (HTTP ${httpStatus}), switching stream`);
            reportPlaybackError(new Error(errorInfo));
          }
          retryMechanismRef.current();
      }
    });

    return () => {
      clearHlsTimeout();
      clearStuckTimer();
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibilityChange);
      }
      if (onCanPlayThrough) {
        audio.removeEventListener("canplaythrough", onCanPlayThrough);
      }
      audio.removeEventListener("timeupdate", syncHeardSong);
      setHlsNowPlaying(null);
      hls.destroy();
    };
  };

  useEffect(() => {
    const audio = document.getElementById("audioPlayer") as HTMLAudioElement;
    if (!audio) return;

    // Play loads the stream itself, and a stop wants no other try
    if (playbackState === PLAYBACK_STATE.STARTED || playbackState === PLAYBACK_STATE.STOPPED) cancelRetry();

    switch (playbackState) {
      case PLAYBACK_STATE.STARTED:
        // Always create a fresh HLS instance on resume. The paused instance's
        // buffer and playlist are stale (segments have rolled off the live
        // window), so startLoad() would fail and trigger the stuck timer.
        // The loadKey bump re-runs the stream-loader effect, whose cleanup
        // destroys the existing HLS before creating a new one.
        isPausedRef.current = false;
        incrementPlayCount(station.slug);
        listeningRef.current?.abandon();
        listeningRef.current = startListeningSession({ slug: station.slug, title: station.title, id: station.id });
        // Pressing play is a new start: all the retries again, also after the
        // player gave up, which leaves none
        retriesRef.current = MAX_TRIES;
        if (streamState?.slug === station.slug) selectStream(streamTypeForPlay());
        setLoadKey(k => k + 1);
        break;
      case PLAYBACK_STATE.STOPPED:
        // A stop (user or exhausted retries) cancels any pending network auto-resume
        waitingForNetworkRef.current = false;
        playbackReportedRef.current = null; // playing again is a new playback
        listeningRef.current?.end("stop", usePlaybackState.getState().stoppedBy);
        listeningRef.current = null;
        // If HLS is active, pause without destroying — keeps MediaSession focus
        if (hlsInstanceRef.current) {
          isPausedRef.current = true;
          hlsInstanceRef.current.stopLoad();
          audio.pause();
        } else {
          audio.pause();
          destroyCurrentStream();
        }
        // Tell the OS we're paused so media controls show the play button
        if ("mediaSession" in navigator) {
          navigator.mediaSession.playbackState = "paused";
        }
        break;
    }
  }, [playbackState]);

  // Send listening_stopped on tab close/navigate away
  useEffect(() => {
    const handleBeforeUnload = () => {
      listeningRef.current?.end("tab_closed");
      listeningRef.current = null;
    };

    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, []);

  // Auto-resume after a network interruption (brief offline / network switch).
  // While offline, failures set waitingForNetworkRef instead of burning retries;
  // once the connection is back we restart fresh from the preferred stream type.
  useEffect(() => {
    const clearRestartTimer = () => {
      if (onlineRestartTimerRef.current) {
        clearTimeout(onlineRestartTimerRef.current);
        onlineRestartTimerRef.current = null;
      }
    };

    const onOnline = () => {
      if (!waitingForNetworkRef.current) return;
      // Give the connection a moment to settle (DNS/DHCP after a network switch)
      clearRestartTimer();
      onlineRestartTimerRef.current = setTimeout(() => {
        onlineRestartTimerRef.current = null;
        // Bail if playback recovered by itself or the user stopped meanwhile
        if (!waitingForNetworkRef.current) return;
        waitingForNetworkRef.current = false;
        retriesRef.current = MAX_TRIES;
        hlsRecoveryRef.current = 0;
        // Offline churn may have downgraded the stream — restart from the best one
        selectStream(firstStreamType(streamTypesOf(station), isInMaintenance()));
        setPlaybackState(PLAYBACK_STATE.BUFFERING);
        setLoadKey((k) => k + 1);
      }, 1000);
    };

    const onOffline = () => {
      clearRestartTimer();
    };

    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      clearRestartTimer();
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, [station.slug]);

  // Stream loader effect — single owner of HLS lifecycle
  useEffect(() => {
    const loadKeyChanged = loadKey !== prevLoadKeyRef.current;
    prevLoadKeyRef.current = loadKey;

    const audio = document.getElementById("audioPlayer") as HTMLAudioElement;
    if (!audio || !streamType) return;

    // If this re-run was triggered by loadKey (resume) but user already stopped
    // (e.g. clicked play then immediately paused — React batches both), bail out.
    if (loadKeyChanged && playbackState === PLAYBACK_STATE.STOPPED) return;

    // The first station selection after page load (station-page deep link, or
    // a category page's restored/default pick) happens without a user gesture,
    // so play() would either reject (NotAllowedError) or hang forever on live
    // MP3 streams — don't load anything yet. Probe autoplay permission and
    // either start as if the visitor pressed play, or stay STOPPED so the UI
    // shows the play button instead of an endless spinner.
    if (autoSelectedNoLoadRef.current === null && !loadKeyChanged) {
      autoSelectedNoLoadRef.current = station.slug;
      setPlaybackState(PLAYBACK_STATE.STOPPED);
      // If the browser already allows sound without a gesture (same-origin
      // click navigation, media engagement, per-site permission), start
      // playback as if the visitor pressed play. The probe keeps blocked
      // visitors from loading a stream that could never start.
      canAutoplayAudio().then((allowed) => {
        if (!allowed) return;
        const { playbackState: current } = usePlaybackState.getState();
        // Bail if the visitor beat the probe to it (played, paused, or
        // switched station) — their action wins over the auto-start.
        if (current !== PLAYBACK_STATE.STOPPED) return;
        if (autoSelectedNoLoadRef.current !== station.slug) return;
        setPlaybackState(PLAYBACK_STATE.STARTED);
      });
      return;
    }

    cancelRetry();
    loadFailedRef.current = false;
    loadStartedAtRef.current = performance.now();

    const streamUrl = getStreamUrl(streamType);
    if (!streamUrl) {
      retryMechanism();
      return;
    }

    setPlaybackState(PLAYBACK_STATE.BUFFERING);

    if (isHttpMixedContent(streamUrl)) {
      openHttpStream(streamUrl);
      return;
    }

    // Station gain, re-decided on every source switch: none on HLS (baked in
    // server-side), audio.volume for a cut, Web Audio for a boost.
    const gainDb = normalizeGainDb(station.audio_gain_db);
    const boost =
      wantsBoost(streamType, gainDb) &&
      boostSupported() &&
      !knownNoCors(streamUrl) &&
      prepareBoostContext();
    boostedUrlRef.current = null;
    if (!boost && isRouted(audio)) {
      // This element only plays CORS sources audibly now: load on a fresh one.
      releaseElement(audio);
      setAudioKey((k) => k + 1);
      return;
    }

    if (streamType === STREAM_TYPE.HLS) {
      audio.removeAttribute("crossorigin");
      applyGainPlan(audio, NO_GAIN);
      let cancelled = false;
      let stopNativeWatchdog: (() => void) | null = null;
      getHls().then((Hls) => {
        if (cancelled) return;
        const hls = new Hls(HLS_CONFIG);
        hlsInstanceRef.current = hls;
        cleanupRef.current = loadHLS(streamUrl, audio, hls, Hls);
        if (!Hls.isSupported()) {
          // Native HLS (iOS Safari): hls.js isn't driving the element, so its
          // stuck-detection never runs — use the element-level stall watchdog.
          stopNativeWatchdog = startStallWatchdog(audio);
        }
      }).catch((error) => {
        // hls.js did not download (a page older than the last deploy asks for
        // a file that is gone, or the connection dropped): nothing else would
        // ever end the spinner, so go on to the next stream
        if (cancelled) return;
        console.warn("[HLS] Player code failed to load, switching stream", error);
        reportPlaybackError(error, "HLS player code failed to load");
        retryMechanismRef.current();
      });
      return () => {
        cancelled = true;
        stopNativeWatchdog?.();
        destroyCurrentStream(audio);
      };
    }

    let boosted = false;
    if (boost) {
      audio.crossOrigin = "anonymous";
      boosted = routeElement(audio);
    }
    if (!boosted) audio.removeAttribute("crossorigin");
    applyGainPlan(audio, planStreamGain(streamType, gainDb, boosted));
    if (boosted) boostedUrlRef.current = streamUrl;

    audio.src = streamUrl;
    audio.play().catch((error) => handlePlayError(error, `Stream error [${streamType}]`));
    const stopWatchdog = startStallWatchdog(audio);
    let cancelled = false;
    if (boosted) {
      // Routed to a context that never starts = silence: play without the boost.
      whenContextRunning(2000).then((running) => {
        if (running || cancelled) return;
        markContextFailed();
        releaseElement(audio);
        setAudioKey((k) => k + 1);
      });
    }
    return () => {
      cancelled = true;
      stopWatchdog();
      destroyCurrentStream(audio);
    };
  }, [streamType, station.slug, loadKey, audioKey]);

  const retryMechanism = () => {
    const audio = document.getElementById("audioPlayer") as HTMLAudioElement;
    if (!audio || loadFailedRef.current) return;

    // Offline: cycling streams can't possibly succeed — don't burn retries or
    // show the error toast. Keep the spinner and let the 'online' listener
    // restart playback once the connection is back.
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      waitingForNetworkRef.current = true;
      setPlaybackState(PLAYBACK_STATE.BUFFERING);
      return;
    }

    loadFailedRef.current = true;
    soundMeter.restart();
    retriesRef.current--;
    const skipHls = isInMaintenance();
    const next = nextStreamType(streamTypesOf(station), streamType, skipHls);
    // In maintenance a station with only an HLS stream has nothing left to try
    const nothingLeft = skipHls && next === STREAM_TYPE.HLS && streamType === STREAM_TYPE.HLS;
    if (retriesRef.current > 0 && next && !nothingLeft) {
      const tryNext = () => {
        selectStream(next);
        // Force a reload even when the chosen type equals the current one —
        // stations with a single stream type would otherwise never actually
        // retry (the loader effect only re-runs when its deps change).
        setLoadKey((k) => k + 1);
      };
      cancelRetry();
      const wait = waitBeforeNextTry(performance.now() - loadStartedAtRef.current);
      // Without a wait, no timer: a phone in the background may never run it
      if (wait > 0) retryTimerRef.current = setTimeout(tryNext, wait);
      else tryNext();
    } else {
      setStreamState((picked) => picked && { ...picked, gaveUp: true });
      setPlaybackState(PLAYBACK_STATE.STOPPED, "error");
      trackStationUnreachable(station.slug, station.title, streamType, station.id);
      if (!nothingLeft) {
        reportPlaybackError(
          new Error(
            `Hasn't been able to connect to the station - ${station.title}. Tried 20 times :P.`,
          ),
        );
        // Full refresh to pick up potentially updated stream URLs
        refreshStations();
      }
      toast.error(
        <div>
          Nu am putut porni postul{" "}
          <strong style={{ fontWeight: "bold" }}>{station.title}</strong>.
          <br />
          <br />
          <span style={{ marginTop: 20 }}>
            Încearcă din nou mai târziu.
          </span>
        </div>,
        {
          position: "top-center",
          autoClose: 9000,
          hideProgressBar: false,
          closeOnClick: true,
          pauseOnHover: true,
          draggable: true,
          progress: undefined,
          theme: "light",
        },
      );
    }
  };

  // Keep ref in sync so HLS timeout/error callbacks always call the latest version
  retryMechanismRef.current = retryMechanism;

  useEffect(() => {
    if ("mediaSession" in navigator) {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: station.now_playing?.song?.name || station.title,
        artist: station.now_playing?.song?.artist?.name || "",
        artwork: [
          {
            src: getValidImageUrl(station.thumbnail_url),
            sizes: "512x512",
            type: "image/png",
          },
        ],
      });

      navigator.mediaSession.setActionHandler("play", () => {

        setPlaybackState(PLAYBACK_STATE.STARTED);
      });

      navigator.mediaSession.setActionHandler("pause", () => {

        setPlaybackState(PLAYBACK_STATE.STOPPED, "media_controls");
      });

      // Hardware media keys mirror the on-screen prev/next buttons: same
      // queue-aware stepper, same wrap-around.
      navigator.mediaSession.setActionHandler("nexttrack", () => {
        stepStation(1);
      });

      navigator.mediaSession.setActionHandler("previoustrack", () => {
        stepStation(-1);
      });
    }
    // Keyed on the displayed fields, not the station object: the 10s polls
    // can mint a new selectedStation identity (e.g. a listener-count change)
    // and re-creating MediaMetadata makes the browser re-fetch/decode the
    // 512px artwork every time — 360×/hour over a long session.
  }, [
    station.slug,
    station.title,
    station.thumbnail_url,
    station.now_playing?.song?.name,
    station.now_playing?.song?.artist?.name,
  ]);

  useSpaceBarPress(() => {
    if (
      playbackState === PLAYBACK_STATE.PLAYING ||
      playbackState === PLAYBACK_STATE.STARTED ||
      playbackState === PLAYBACK_STATE.BUFFERING
    ) {
      setPlaybackState(PLAYBACK_STATE.STOPPED);
      return;
    }

    if (playbackState === PLAYBACK_STATE.STOPPED) {
      setPlaybackState(PLAYBACK_STATE.STARTED);
    }
  });

  // Prev/next station. The queue depends on where the current station was
  // picked from (usePlayer.playbackSource): the favourites strip cycles the
  // favourites, everything else cycles the full sorted list.
  const stepStation = (direction: 1 | -1) => {
    const current = ctxRef.current;
    const currentStation = current.selectedStation;
    if (!currentStation) return;

    const nextStation = getAdjacentStation({
      allStations: current.sortedStations || current.stations || [],
      favouriteStations: current.favouriteStations || [],
      source: usePlayer.getState().playbackSource,
      currentSlug: currentStation.slug,
      direction,
    });
    if (!nextStation) return;

    // Inside the click: a plain-http stream's window may only open now
    openStationWindowInGesture(nextStation, !!current.maintenance);
    setCtx({ selectedStation: nextStation });
    if (!current.inPagePlayback) {
      window.history.pushState(null, "", `/${nextStation.slug}/`);
    }
  };

  // Bare glyphs for the amber play button
  const renderPlayIcon = () => {
    switch (playbackState) {
      case PLAYBACK_STATE.STARTED:
      case PLAYBACK_STATE.BUFFERING:
        return <Loading />;
      case PLAYBACK_STATE.PLAYING:
        return (
          <svg width={22} height={22} viewBox="0 0 24 24" focusable="false" aria-hidden="true">
            <path fill="currentColor" d="M7 5h3.6v14H7zM13.4 5H17v14h-3.6z" />
          </svg>
        );
      default:
        return (
          <svg width={22} height={22} viewBox="0 0 24 24" focusable="false" aria-hidden="true">
            <path
              fill="currentColor"
              d="M8.2 5.6v12.8a.7.7 0 0 0 1.06.6l10.2-6.4a.7.7 0 0 0 0-1.2L9.26 5a.7.7 0 0 0-1.06.6z"
            />
          </svg>
        );
    }
  };

  return (
    <>
      <div className={styles.player_gradient_overlay} />
      {(expanded || menuOpen) && (
        <div
          className={styles.player_backdrop}
          aria-hidden="true"
          onClick={() => {
            setExpanded(false);
            setMenuOpen(false);
          }}
        />
      )}
      <div className={styles.radio_player_container} ref={playerContainerRef} data-radio-player>
        <MaintenanceNotice />
        {blockedStream?.slug === station.slug && (
          <button
            type="button"
            className={styles.open_stream}
            data-open-stream
            onClick={() => {
              if (blockedStream && openStreamWindow(station.slug, blockedStream.url)) setBlockedStream(null);
            }}
          >
            <span className={styles.open_stream_icon} aria-hidden="true">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
                <path d="M8.2 5.6v12.8a.7.7 0 0 0 1.06.6l10.2-6.4a.7.7 0 0 0 0-1.2L9.26 5a.7.7 0 0 0-1.06.6z" />
              </svg>
            </span>
            <span>
              Atinge aici ca să pornești {station.title}
              <small className={styles.open_stream_hint}>Postul se aude într-o fereastră separată</small>
            </span>
          </button>
        )}
        <div
          className={`${styles.radio_player} ${expanded || menuOpen ? styles.radio_player_open : ""}`}
          onClick={onRowClick}
        >
        {/* Decorative twin of the station_info trigger (which carries the a11y
            semantics) — hidden from AT but tappable (via the card's click
            handler), so the chevron itself closes the menu once it points down */}
        <span
          className={`${styles.player_handle} ${menuOpen ? styles.player_handle_open : ""}`}
          aria-hidden="true"
          data-player-handle
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M18 15l-6-6-6 6" />
          </svg>
        </span>
        <div
          className={`${styles.player_menu} ${menuOpen ? styles.player_menu_open : ""}`}
          role="menu"
          aria-hidden={!menuOpen}
          aria-label={`Opțiuni pentru ${station.title}`}
          data-menu-ignore
        >
          <div className={styles.menu_clip}>
          <div className={styles.menu_inner}>
            <div className={styles.menu_status}>
              <span
                className={`${styles.menu_live_dot} ${!isStationUp ? styles.menu_live_dot_off : ""}`}
              />
              <span
                className={`${styles.menu_live_label} ${!isStationUp ? styles.menu_live_label_off : ""}`}
              >
                {isStationUp ? "În direct" : "Indisponibil"}
              </span>
              {isStationUp && station.total_listeners > 0 && (
                <span className={styles.menu_listeners}>
                  · {roPlural(station.total_listeners, "ascultător", "ascultători")}{" "}
                  acum
                </span>
              )}
            </div>
            <button
              className={styles.menu_item}
              role="menuitem"
              onClick={() => toggleFavourite(station.slug)}
            >
              <span className={styles.menu_item_icon}>
                <Heart color={isFavorite ? "red" : "white"} defaultColor={"red"} />
              </span>
              <span className={styles.menu_item_label}>
                {isFavorite ? "Elimină de la favorite" : "Adaugă la favorite"}
              </span>
            </button>
            {youtube && (
              <a
                className={styles.menu_item}
                role="menuitem"
                href={youtube.url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => setMenuOpen(false)}
              >
                <span className={styles.menu_item_icon}>
                  <img src="/icons/youtube.svg" alt="" width={18} height={18} />
                </span>
                <span className={styles.menu_item_text}>
                  <span className={styles.menu_item_label}>
                    {youtube.isVideo ? "Deschide melodia pe YouTube" : "Caută melodia pe YouTube"}
                  </span>
                  <span className={styles.menu_item_sublabel}>{songText}</span>
                </span>
              </a>
            )}
            {/* The history comes from the API: none while it is in maintenance */}
            {!inMaintenance && (
              <button
                className={styles.menu_item}
                role="menuitem"
                onClick={openRecentSongs}
              >
                <span className={styles.menu_item_icon}>
                  <svg
                    width="18"
                    height="18"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <circle cx="12" cy="12" r="10" />
                    <polyline points="12 6 12 12 16 14" />
                  </svg>
                </span>
                <span className={styles.menu_item_label}>Melodii difuzate recent</span>
              </button>
            )}
            <button
              className={styles.menu_item}
              role="menuitem"
              onClick={shareStation}
            >
              <span className={styles.menu_item_icon}>
                <svg
                  width="18"
                  height="18"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="M4 12v7a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7" />
                  <polyline points="16 6 12 2 8 6" />
                  <line x1="12" y1="2" x2="12" y2="15" />
                </svg>
              </span>
              <span className={styles.menu_item_label}>Distribuie postul</span>
            </button>
            {ctx.inPagePlayback && (
              <a
                className={styles.menu_item}
                role="menuitem"
                href={`/${station.slug}/`}
                onClick={() => setMenuOpen(false)}
              >
                <span className={styles.menu_item_icon}>
                  <svg
                    width="18"
                    height="18"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
                    <polyline points="15 3 21 3 21 9" />
                    <line x1="10" y1="14" x2="21" y2="3" />
                  </svg>
                </span>
                <span className={styles.menu_item_label}>Pagina postului</span>
              </a>
            )}
          </div>
          </div>
        </div>
        {ctx.inPagePlayback && (
          <div
            className={`${styles.expanded_panel} ${expanded ? styles.expanded_panel_open : ""}`}
            aria-hidden={!expanded}
            data-menu-ignore
          >
            <div className={styles.expanded_clip}>
            <div className={styles.expanded_scroll}>
              {station.description && (
                <div>
                  <div className={styles.expanded_row_head}>
                    <p className={styles.expanded_label}>Despre post</p>
                    {station.total_listeners > 0 && (
                      <span className={styles.expanded_listeners}>
                        {station.total_listeners} <HeadphoneIcon /> acum
                      </span>
                    )}
                  </div>
                  <p className={styles.expanded_description}>{station.description}</p>
                </div>
              )}

              {!inMaintenance && (
              <div>
                <div className={styles.expanded_row_head}>
                  <p className={styles.expanded_label}>Difuzate recent</p>
                  <a className={styles.expanded_page_link} href={`/${station.slug}/`}>
                    Pagina postului →
                  </a>
                </div>
                {historyLoading && !history?.length ? (
                  <p className={styles.expanded_empty}>Se încarcă istoricul…</p>
                ) : history?.length ? (
                  <div className={styles.expanded_history}>
                    {history.map((item) => (
                      <div
                        className={styles.history_row}
                        key={`${item.timestamp}-${item.song?.id}`}
                      >
                        <img
                          className={styles.history_thumb}
                          src={getValidImageUrl(
                            item.song?.thumbnail_url,
                            getValidImageUrl(station.thumbnail_url),
                          )}
                          alt=""
                          loading="lazy"
                          onError={(e) =>
                            stepImageFallback(e.currentTarget, station.thumbnail_url)
                          }
                        />
                        <span className={styles.history_titles}>
                          <span className={styles.history_song}>{item.song?.name}</span>
                          {item.song?.artist?.name && (
                            <span className={styles.history_artist}>
                              {item.song.artist.name}
                            </span>
                          )}
                          <span className={styles.history_time}>
                            {new Date(item.timestamp).toLocaleTimeString("ro-RO", {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </span>
                        </span>
                      </div>
                    ))}
                  </div>
                ) : history ? (
                  <p className={styles.expanded_empty}>
                    Istoricul nu este disponibil pentru acest post.
                  </p>
                ) : expanded && (
                  <p className={styles.expanded_empty} role="alert">
                    Nu am putut încărca istoricul.{" "}
                    <button
                      type="button"
                      className={styles.expanded_retry}
                      onClick={() => setHistoryAttempt((n) => n + 1)}
                    >
                      Încearcă din nou
                    </button>
                  </p>
                )}
              </div>
              )}
            </div>
            </div>
          </div>
        )}
        <div className={styles.player_container} data-player-row>
          <div className={styles.image_container}>
            <img
              src={getValidImageUrl(
                station.now_playing?.song?.thumbnail_url || station.thumbnail_url
              )}
              alt={`${station.title} | Radio Creștin`}
              className={styles.station_thumbnail}
              onError={(e) => stepImageFallback(e.currentTarget, station.thumbnail_url)}
            />
          </div>

          <div
            className={styles.station_info}
            role="button"
            tabIndex={0}
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            // Named by the station and song it shows; the title describes it
            title="Opțiunile postului"
            data-player-info
            onKeyDown={(e) => {
              if (e.repeat) return;
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                setMenuOpen((v) => !v);
              }
            }}
          >
            <h2 className={styles.station_title}>{station.title}</h2>
            {station.uptime?.is_up !== false ? (
              <>
                {shownSongText && (
                  <div
                    className={`${styles.song_ticker} ${
                      songAnim === "leave"
                        ? styles.ticker_leave
                        : songAnim === "enter"
                          ? styles.ticker_enter
                          : ""
                    }`}
                    data-marquee={tickerMarquee ? "true" : undefined}
                    ref={tickerRef}
                  >
                    <span
                      className={styles.ticker_inner}
                      style={
                        tickerMarquee
                          ? { animationDuration: `${tickerDuration}s` }
                          : undefined
                      }
                    >
                      {tickerMarquee ? (
                        <>
                          {shownSongText}
                          <span className={styles.ticker_sep} aria-hidden="true">·</span>
                          <span className={styles.ticker_copy} aria-hidden="true">{shownSongText}</span>
                          <span className={styles.ticker_sep} aria-hidden="true">·</span>
                        </>
                      ) : (
                        shownSongText
                      )}
                    </span>
                  </div>
                )}
              </>
            ) : (
              <OfflineStatus size="small" />
            )}
          </div>

          <div className={styles.volume_slider} data-menu-ignore>
            <input
              type="range"
              min="0"
              max="100"
              value={playerVolume}
              className={styles.slider}
              onChange={(e) => setPlayerVolume(Number(e.target.value))}
              aria-label="Volum"
              style={{ '--fill-percent': `${playerVolume}%` } as React.CSSProperties}
            />
          </div>

          <div className={styles.play_button_container}>
            <StationAnnouncementsBell
              stationSlug={station.slug}
              stationTitle={station.title}
              variant="player"
            />
            <button
              aria-label={isFavorite ? "Elimină de la favorite" : "Adaugă la favorite"}
              className={styles.heart_ghost}
              onClick={() => toggleFavourite(station.slug)}
            >
              <Heart color={isFavorite ? "red" : "white"} defaultColor={"red"} />
            </button>
            <button
              type="button"
              aria-label="Postul anterior"
              title="Postul anterior"
              className={styles.skip_button}
              onClick={() => stepStation(-1)}
            >
              <SkipPreviousIcon />
            </button>
            <button
              aria-label={
                playbackState === PLAYBACK_STATE.PLAYING ||
                playbackState === PLAYBACK_STATE.STARTED ||
                playbackState === PLAYBACK_STATE.BUFFERING
                  ? "Pauză"
                  : "Redă"
              }
              className={styles.play_button}
              onClick={() => {
                if (
                  playbackState === PLAYBACK_STATE.PLAYING ||
                  playbackState === PLAYBACK_STATE.STARTED ||
                  playbackState === PLAYBACK_STATE.BUFFERING
                ) {
                  setPlaybackState(PLAYBACK_STATE.STOPPED);
                  return;
                }

                if (playbackState === PLAYBACK_STATE.STOPPED) {
                  setPlaybackState(PLAYBACK_STATE.STARTED);
                }
              }}
            >
              <span className={styles.play_icon} aria-hidden="true">
                {renderPlayIcon()}
              </span>
            </button>
            <button
              type="button"
              aria-label="Postul următor"
              title="Postul următor"
              className={styles.skip_button}
              onClick={() => stepStation(1)}
            >
              <SkipNextIcon />
            </button>
          </div>
        </div>

        {/* ph-no-capture keeps this element out of PostHog session replay —
            replay otherwise rebuilds it with the live stream src and plays
            radio audio while the recording is being watched. */}
        <audio
          className="ph-no-capture"
          preload="none"
          id="audioPlayer"
          key={audioKey}
          onPlaying={(e) => {
            if (isDestroyingRef.current) return;
            // Sound: cancel any pending network auto-resume
            waitingForNetworkRef.current = false;
            // a playback for the announcement waits: once per station started (not per recovery)
            if (playbackReportedRef.current !== station.slug) {
              playbackReportedRef.current = station.slug;
              reportPlayback(station.slug);
            }
            setPlaybackState(PLAYBACK_STATE.PLAYING);
            setHasError(false);
            if ("mediaSession" in navigator) navigator.mediaSession.playbackState = "playing";
          }}
          onTimeUpdate={(e) => {
            if (isDestroyingRef.current) return;
            // Healthy playback, not a second of sound between two failures:
            // refill the retries so long sessions survive many hiccups.
            const heard = soundMeter.move(e.currentTarget.currentTime, performance.now());
            if (heard < RETRY_REFILL_SOUND_S) return;
            retriesRef.current = MAX_TRIES;
            hlsRecoveryRef.current = 0;
          }}
          onPlay={(e) => {
            if (isDestroyingRef.current) return;
            setPlaybackState(PLAYBACK_STATE.PLAYING);
            setHasError(false);
          }}
          onPause={(e) => {
            if (isDestroyingRef.current) return;
            if (isPausedRef.current) return; // We initiated the pause via stopLoad — don't re-trigger STOPPED
            // Chrome pauses the element itself when its stream fails: nobody
            // pressed pause, and the next try is on its way
            if (loadFailedRef.current) return;
            // Browser paused the element on its own while the connection is
            // down (iOS does this on network loss). The user didn't stop —
            // keep the interruption resumable instead of flipping to STOPPED.
            if (
              typeof navigator !== "undefined" &&
              navigator.onLine === false &&
              usePlaybackState.getState().playbackState !== PLAYBACK_STATE.STOPPED
            ) {
              waitingForNetworkRef.current = true;
              setPlaybackState(PLAYBACK_STATE.BUFFERING);
              return;
            }
            // Live radio has no end: the server closed the connection (a restart)
            if (e.currentTarget.ended) {
              retryMechanism();
              return;
            }
            setPlaybackState(PLAYBACK_STATE.STOPPED, "browser");
          }}
          onWaiting={(e) => {
            if (isDestroyingRef.current) return;
            // Stalling while offline = network interruption; flag it so the
            // 'online' listener restarts the stream when the connection returns.
            if (typeof navigator !== "undefined" && navigator.onLine === false) {
              waitingForNetworkRef.current = true;
            }
            setPlaybackState(PLAYBACK_STATE.BUFFERING);
          }}
          onError={(e) => {
            if (isDestroyingRef.current) return;
            const boostedUrl = boostedUrlRef.current;
            if (boostedUrl && isRouted(e.currentTarget)) {
              // A boosted (CORS-mode) load failed: most likely the stream
              // doesn't allow CORS. Play it again without the boost on a fresh
              // element; a stream that is really down then fails there and
              // takes the normal retry path.
              // Like a stream switch: the play() rejection and the pause
              // that follow this error must not count as a failure or a stop.
              isDestroyingRef.current = true;
              setTimeout(() => { isDestroyingRef.current = false; }, 0);
              boostedUrlRef.current = null;
              markNoCors(boostedUrl);
              releaseElement(e.currentTarget);
              setAudioKey((k) => k + 1);
              return;
            }
            if (loadFailedRef.current) return;
            setHasError(true);
            const mediaError = (e.target as HTMLAudioElement)?.error;
            reportPlaybackError(
              new Error(
                `Audio error - station: ${station.title}, code: ${mediaError?.code}, message: ${mediaError?.message || "unknown"}`,
              ),
            );
            retryMechanism();
          }}
        />
      </div>
      </div>
    </>
  );
}
