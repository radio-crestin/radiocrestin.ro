import {
  useContext,
  useState,
  useEffect,
  useMemo,
  useRef,
  useCallback,
  type SyntheticEvent,
} from "react";

import styles from "./styles.module.scss";
import { Context } from "@/context/ContextProvider";
import ShareOnSocial from "@/components/ShareOnSocial";
import NavMenu from "@/components/NavMenu";
import { SnowLedge, WinterScene } from "@/components/Winter";
import StationRating from "@/components/Reviews/StationRating";
import { StationAnnouncementsBell } from "@/components/Announcements";
import SongHistory from "@/components/SongHistory";
import songHistoryStyles from "@/components/SongHistory/styles.module.scss";
import usePlaybackState from "@/store/usePlaybackState";
import useSwapTransition from "@/hooks/useSwapTransition";
import { PLAYBACK_STATE } from "@/models/enum";
import PlayIcon from "@/icons/Play";
import HeadphoneIcon from "@/icons/Headphone";
import {
  DEFAULT_RADIO_IMG,
  getValidImageUrl,
  roPlural,
  stationThumbImgProps,
  stepImageFallback,
} from "@/utils";
import { getStationColors } from "@/utils/stationColors";
import { songYoutubeLink } from "@/utils/songShare";
import { phoneUrl, whatsappUrl } from "@/utils/stationContacts";

const handleImgError = (e: SyntheticEvent<HTMLImageElement>) => {
  stepImageFallback(e.currentTarget);
};

// Outbound station links carry utm_source so the traffic we send shows up
// *named* in stations' own analytics — GA4/Matomo/Plausible parse utm_*
// natively, while a bare ?ref= is ignored by all of them unless the
// destination site custom-parses it; URL() keeps existing query/fragments intact
const withUtm = (url: string) => {
  try {
    const u = new URL(url);
    u.searchParams.set("utm_source", "radiocrestin.ro");
    u.searchParams.set("utm_medium", "referral");
    return u.toString();
  } catch {
    return url;
  }
};

// Station-color ambience for the hero, drawn into a canvas instead of CSS
// gradients: browsers rasterize gradients at 8 bits/channel, so long soft
// fades over a dark ground show visible banding lines (worst on wide-gamut
// displays). Rendering per-pixel lets us add ±1-level noise before
// quantization — proper dithering, invisible as texture, no bands.
const WASH_W = 1400;
const WASH_H = 680;
const WASH_ALPHA_A = 0.22;
const WASH_ALPHA_B = 0.16;
const WASH_FADE_END = 0.46; // tint fully dissolved at 46% of height

const hexToRgb = (hex: string): [number, number, number] => {
  const h = hex.replace("#", "");
  return [
    parseInt(h.slice(0, 2), 16),
    parseInt(h.slice(2, 4), 16),
    parseInt(h.slice(4, 6), 16),
  ];
};

const smoothstep = (x: number) => {
  const t = Math.min(1, Math.max(0, x));
  return t * t * (3 - 2 * t);
};

// Blend in linear light so midpoints stay lively instead of muddy
const lin = (c: number) => Math.pow(c / 255, 2.2);
const gam = (c: number) => Math.pow(c, 1 / 2.2) * 255;

// SSR'd CSS stand-in for the canvas: the canvas has no pixels until the
// bundle loads and hydration runs, which reads as the tint popping in after
// a hard refresh. This div carries the same blend as plain gradients so it
// paints with the static HTML; the canvas hides it the moment it draws, so
// any banding is gone before it can register.
const washFallbackStyle = (primary: string, secondary: string) => {
  const A = hexToRgb(primary).map(lin);
  const B = hexToRgb(secondary).map(lin);
  const stop = (u: number) => {
    const t = smoothstep(u);
    const c = A.map((a, i) => Math.round(gam(a + (B[i] - a) * t)));
    const alpha = WASH_ALPHA_A + (WASH_ALPHA_B - WASH_ALPHA_A) * t;
    return `rgba(${c[0]},${c[1]},${c[2]},${+alpha.toFixed(4)})`;
  };
  // Quarter-point samples of the smoothstep ramp the canvas draws, and the
  // same 1 - smoothstep(y / WASH_FADE_END) vertical dissolve as a mask
  const background = `linear-gradient(100deg, ${stop(0)} 0%, ${stop(0.25)} 25%, ${stop(0.5)} 50%, ${stop(0.75)} 75%, ${stop(1)} 100%)`;
  const mask = `linear-gradient(180deg, rgba(0,0,0,1) 0%, rgba(0,0,0,0.844) ${WASH_FADE_END * 25}%, rgba(0,0,0,0.5) ${WASH_FADE_END * 50}%, rgba(0,0,0,0.156) ${WASH_FADE_END * 75}%, rgba(0,0,0,0) ${WASH_FADE_END * 100}%)`;
  // transition:none — reset.scss puts a 0.2s opacity/color transition on every
  // element, which would turn the hide below into a 200ms fade stacked on top
  // of the freshly drawn canvas (reads as a dark pulse at hydration)
  return { background, WebkitMaskImage: mask, maskImage: mask, transition: "none" };
};

const paintWash = (ctx2d: CanvasRenderingContext2D, primary: string, secondary: string) => {
  const A = hexToRgb(primary).map(lin);
  const B = hexToRgb(secondary).map(lin);

  // The blend ramp only varies along one axis, so precompute it as a LUT
  // indexed by the pre-smoothstep mix and keep the pow-heavy linear-light
  // math out of the pixel loop (was 3 Math.pow per pixel — ~54ms desktop
  // / ~295ms on a slow phone for one draw; now ~9ms / ~43ms). 1024 steps
  // out-resolve the 8-bit output, and the dither hides the quantization.
  const LUT_N = 1024;
  const lut = new Float64Array(LUT_N * 4);
  for (let j = 0; j < LUT_N; j++) {
    const t = smoothstep(j / (LUT_N - 1));
    lut[j * 4] = gam(A[0] + (B[0] - A[0]) * t);
    lut[j * 4 + 1] = gam(A[1] + (B[1] - A[1]) * t);
    lut[j * 4 + 2] = gam(A[2] + (B[2] - A[2]) * t);
    lut[j * 4 + 3] = (WASH_ALPHA_A + (WASH_ALPHA_B - WASH_ALPHA_A) * t) * 255;
  }

  const img = ctx2d.createImageData(WASH_W, WASH_H);
  const data = img.data;
  // xorshift32 for the dither — two draws per pixel make Math.random the
  // next bottleneck once the pow calls are gone
  let seed = 0x2f6e2b1;
  let i = 0;
  for (let y = 0; y < WASH_H; y++) {
    const fade = 1 - smoothstep(y / WASH_H / WASH_FADE_END);
    const drift = (y / WASH_H) * 0.08;
    for (let x = 0; x < WASH_W; x++) {
      // ~100deg blend: mostly left→right with a slight vertical drift
      const k = ((((x / WASH_W) * 0.92 + drift) * (LUT_N - 1)) | 0) * 4;
      // ±1-level noise dithers the quantization steps away
      seed ^= seed << 13; seed ^= seed >>> 17; seed ^= seed << 5;
      const n = ((seed >>> 0) / 4294967296 - 0.5) * 2.5;
      seed ^= seed << 13; seed ^= seed >>> 17; seed ^= seed << 5;
      const na = ((seed >>> 0) / 4294967296 - 0.5) * 2.5;
      data[i++] = lut[k] + n;
      data[i++] = lut[k + 1] + n;
      data[i++] = lut[k + 2] + n;
      data[i++] = lut[k + 3] * fade + na;
    }
  }
  ctx2d.putImageData(img, 0, 0);
};

const StationWash = ({ primary, secondary }: { primary: string; secondary: string }) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const fallbackRef = useRef<HTMLDivElement>(null);
  const fallbackStyle = useMemo(() => washFallbackStyle(primary, secondary), [primary, secondary]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx2d = canvas.getContext("2d");
    if (!ctx2d) return;

    // Paint after the next frame, not in this effect: on a station click
    // React flushes passive effects synchronously inside the click task, so
    // the pixel loop would hold back the frame answering the click (INP).
    // Until then the CSS stand-in shows the new colors — the previous
    // station's pixels are cleared so they can't sit on top of it.
    ctx2d.clearRect(0, 0, WASH_W, WASH_H);
    if (fallbackRef.current) fallbackRef.current.style.display = "";
    let paintTimer: ReturnType<typeof setTimeout> | undefined;
    const raf = requestAnimationFrame(() => {
      paintTimer = setTimeout(() => {
        paintWash(ctx2d, primary, secondary);
        // Hide the CSS stand-in in the same task as the pixel write: both land
        // in one frame, so the two layers never stack into a double-depth tint.
        // display (not opacity) — it can't be caught by any transition rule.
        if (fallbackRef.current) fallbackRef.current.style.display = "none";
      }, 0);
    });
    return () => {
      cancelAnimationFrame(raf);
      clearTimeout(paintTimer);
    };
  }, [primary, secondary]);

  return (
    <>
      <div
        ref={fallbackRef}
        className={styles.wash}
        style={fallbackStyle}
        aria-hidden="true"
      />
      <canvas
        ref={canvasRef}
        width={WASH_W}
        height={WASH_H}
        className={styles.wash}
        aria-hidden="true"
      />
    </>
  );
};

const PauseIcon = () => (
  <svg width={18} height={18} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M7 5.5c0-.83.67-1.5 1.5-1.5h1c.83 0 1.5.67 1.5 1.5v13c0 .83-.67 1.5-1.5 1.5h-1A1.5 1.5 0 0 1 7 18.5v-13zM13 5.5c0-.83.67-1.5 1.5-1.5h1c.83 0 1.5.67 1.5 1.5v13c0 .83-.67 1.5-1.5 1.5h-1a1.5 1.5 0 0 1-1.5-1.5v-13z" />
  </svg>
);

const GlobeIcon = () => (
  <svg
    width={15}
    height={15}
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <circle cx="12" cy="12" r="10" />
    <path d="M2 12h20" />
    <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
  </svg>
);

const FacebookIcon = () => (
  <svg width={14} height={14} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M13.4 21v-8.2h2.76l.42-3.2H13.4V7.55c0-.93.26-1.56 1.59-1.56h1.7V3.13C16.4 3.09 15.4 3 14.24 3c-2.45 0-4.12 1.49-4.12 4.23v2.36H7.35v3.2h2.77V21h3.28z" />
  </svg>
);

const PhoneIcon = () => (
  <svg width={14} height={14} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2c.27-.27.67-.36 1.02-.24 1.12.37 2.33.57 3.58.57.55 0 1 .45 1 1V20c0 .55-.45 1-1 1A17 17 0 0 1 3 4c0-.55.45-1 1-1h3.5c.55 0 1 .45 1 1 0 1.25.2 2.46.57 3.58.11.35.03.74-.25 1.02L6.6 10.8z" />
  </svg>
);

const WhatsAppIcon = () => (
  <svg width={14} height={14} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2.05 22l5.25-1.38a9.9 9.9 0 0 0 4.74 1.21c5.46 0 9.91-4.45 9.91-9.91C21.95 6.45 17.5 2 12.04 2zm5.82 14.07c-.25.69-1.44 1.32-1.98 1.37-.51.05-.99.24-3.33-.69-2.82-1.11-4.6-4-4.74-4.18-.14-.19-1.13-1.5-1.13-2.87 0-1.36.71-2.03.97-2.31.25-.27.55-.34.73-.34l.53.01c.17.01.4-.06.62.48.23.55.78 1.91.85 2.05.07.14.11.3.02.48-.09.19-.14.3-.27.46-.14.16-.29.36-.41.48-.14.14-.28.29-.12.56.16.27.71 1.17 1.52 1.9 1.05.93 1.93 1.22 2.2 1.36.27.14.43.12.59-.07.16-.19.68-.79.86-1.06.18-.27.36-.23.61-.14.25.09 1.59.75 1.86.89.27.14.45.2.52.32.07.11.07.66-.18 1.35z" />
  </svg>
);

const Navigation = () => (
  <nav className={styles.nav}>
    <div className={styles.internal_links}>
      <a href={"/"} className={styles.logo}>
        <img
          loading={"lazy"}
          src={"/images/radiocrestin_logo.png"}
          width={40}
          height={40}
          alt={"Sigla Radio Creștin"}
        />
        <span>Radio Creștin</span>
      </a>
    </div>
    <NavMenu>
      {/* Phones have Share beside Site and Facebook (share_in_links) */}
      <span className={styles.share_in_nav}>
        <ShareOnSocial placement="nav" />
      </span>
    </NavMenu>
  </nav>
);

const ContentLeft = () => {
  const { ctx } = useContext(Context);
  const { selectedStation } = ctx;
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);

  // Auto-open history modal if on /recent-songs route
  useEffect(() => {
    if (window.location.pathname.includes("/recent-songs")) {
      setIsHistoryOpen(true);
    }
  }, []);

  const handleOpenHistory = useCallback(() => {
    if (!selectedStation) return;
    setIsHistoryOpen(true);
    window.history.pushState(null, "", `/${selectedStation.slug}/recent-songs/`);
  }, [selectedStation]);

  const handleCloseHistory = useCallback(() => {
    setIsHistoryOpen(false);
    if (selectedStation) {
      window.history.replaceState(null, "", `/${selectedStation.slug}/`);
    }
  }, [selectedStation]);

  // The bottom player's "now playing" menu asks for the history modal via event
  useEffect(() => {
    const onOpenRequest = () => handleOpenHistory();
    window.addEventListener("rc:open-song-history", onOpenRequest);
    return () => window.removeEventListener("rc:open-song-history", onOpenRequest);
  }, [handleOpenHistory]);

  // Handle browser back button
  useEffect(() => {
    const handlePopState = () => {
      const onRecentSongs = window.location.pathname.includes("/recent-songs");
      setIsHistoryOpen(onRecentSongs);
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  const song = selectedStation?.now_playing?.song;

  // Two-phase text swap: the rendered title/artist trail the live data by
  // one 170ms fade-out, then the new text fades in. Plays for the SSR'd
  // station name → live song handoff, song changes and station switches;
  // memoized on primitives so live polls with unchanged data are no-ops.
  const liveInfo = useMemo(
    () =>
      song?.name
        ? {
            kind: "song" as const,
            name: song.name,
            artist: song.artist?.name || "",
            youtubeUrl: songYoutubeLink(song.name, song.artist?.name || "", song.youtube_url).url,
          }
        : { kind: "station" as const, name: selectedStation?.title || "", artist: "", youtubeUrl: "" },
    [song?.name, song?.artist?.name, song?.youtube_url, selectedStation?.title]
  );
  const { shown: shownInfo, anim: infoAnim } = useSwapTransition(
    liveInfo,
    (a, b) =>
      a.kind === b.kind && a.name === b.name && a.artist === b.artist && a.youtubeUrl === b.youtubeUrl,
  );

  if (!selectedStation) return null;

  const songThumb =
    song?.thumbnail_url && getValidImageUrl(song.thumbnail_url) !== DEFAULT_RADIO_IMG
      ? getValidImageUrl(song.thumbnail_url)
      : null;

  return (
    <div className={styles.left_content}>
      <div className={styles.np_card}>
        <SnowLedge />
        <div className={styles.np_header}>În difuzare acum</div>
        {songThumb ? (
          <div className={styles.container_img_plus_thumb}>
            {/* Desktop LCP candidate. Stays lazy so the CSS-hidden mobile
                card never downloads it; the priority hint applies once
                it's observed on desktop */}
            <img
              loading={"lazy"}
              fetchPriority="high"
              src={songThumb}
              alt={song?.name || selectedStation.title}
              width={224}
              height={224}
              onError={(e) =>
                stepImageFallback(e.currentTarget, selectedStation.thumbnail_url)
              }
            />
            <img
              loading={"lazy"}
              src={getValidImageUrl(selectedStation.thumbnail_url)}
              alt={selectedStation.title}
              className={styles.img_thumb}
              width={224}
              height={224}
              onError={handleImgError}
            />
          </div>
        ) : (
          <img
            loading={"lazy"}
            fetchPriority="high"
            src={getValidImageUrl(selectedStation.thumbnail_url)}
            {...stationThumbImgProps(selectedStation.thumbnail_url, 224)}
            alt={selectedStation.title}
            width={224}
            height={224}
            onError={handleImgError}
          />
        )}
        <div
          className={`${styles.station_info} ${
            infoAnim === "leave"
              ? styles.info_leave
              : infoAnim === "enter"
                ? styles.info_enter
                : ""
          }`}
        >
          {shownInfo.kind === "song" ? (
            <a
              href={shownInfo.youtubeUrl}
              target="_blank"
              rel="noopener noreferrer"
              className={styles.youtube_link}
              title="Caută melodia pe YouTube"
            >
              {/* Icon outside the clamp box: long titles ellipsize but the
                  YouTube glyph stays pinned to the right, always visible */}
              <div className={styles.title_row}>
                <h2>{shownInfo.name}</h2>
                <img
                  src="/icons/youtube.svg"
                  alt="YouTube"
                  width={18}
                  height={18}
                  className={styles.youtube_icon}
                />
              </div>
              <p>{shownInfo.artist}</p>
            </a>
          ) : (
            <>
              <h2>{shownInfo.name}</h2>
              <p>În direct</p>
            </>
          )}
        </div>
        {/* The history comes from the API: none while it is in maintenance */}
        {!ctx.maintenance && (<>
        <a
          className={`${songHistoryStyles.history_button} ${styles.np_history_button}`}
          href={`/${selectedStation.slug}/recent-songs/`}
          onClick={(e) => {
            e.preventDefault();
            handleOpenHistory();
          }}
          title="Melodii difuzate recent"
        >
          <svg
            width={16}
            height={16}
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
          Melodii difuzate recent
        </a>
        <SongHistory
          stationSlug={selectedStation.slug}
          stationTitle={selectedStation.title}
          stationThumbnailUrl={selectedStation.thumbnail_url}
          isOpen={isHistoryOpen}
          onClose={handleCloseHistory}
        />
        </>)}
      </div>
    </div>
  );
};

const ContentRight = () => {
  const { ctx } = useContext(Context);
  const station = ctx.selectedStation;
  const playbackState = usePlaybackState((s) => s.playbackState);
  const setPlaybackState = usePlaybackState((s) => s.setPlaybackState);

  const [descExpanded, setDescExpanded] = useState(false);
  // Two-phase animation states: while opening, overflow stays hidden so a
  // scrollbar can't flash mid-glide on texts that end up fitting; while
  // closing, the text stays unclamped so it doesn't snap, and the ellipsis
  // clamp returns only when the transition ends
  const [descOpening, setDescOpening] = useState(false);
  const [descClosing, setDescClosing] = useState(false);
  const [descOverflows, setDescOverflows] = useState(false);
  const descRef = useRef<HTMLParagraphElement>(null);
  const descAnimTimer = useRef<number | undefined>(undefined);

  const toggleDesc = () => {
    window.clearTimeout(descAnimTimer.current);
    if (descExpanded && !descClosing) {
      if (descRef.current) descRef.current.scrollTop = 0;
      setDescOpening(false);
      setDescClosing(true);
      descAnimTimer.current = window.setTimeout(() => {
        setDescExpanded(false);
        setDescClosing(false);
      }, 380);
    } else if (!descExpanded) {
      setDescExpanded(true);
      setDescOpening(true);
      descAnimTimer.current = window.setTimeout(() => setDescOpening(false), 380);
    }
  };

  // Collapse the description when switching stations in-page
  useEffect(() => {
    window.clearTimeout(descAnimTimer.current);
    setDescExpanded(false);
    setDescOpening(false);
    setDescClosing(false);
  }, [station?.slug]);

  useEffect(() => () => window.clearTimeout(descAnimTimer.current), []);

  // Only offer "Citește mai mult" when the clamp actually hides text
  useEffect(() => {
    if (descExpanded) return;
    const el = descRef.current;
    if (el) {
      setDescOverflows(el.scrollHeight > el.clientHeight + 2);
    }
  }, [station?.slug, station?.description, descExpanded]);

  if (!station) return null;

  const isConnecting =
    playbackState === PLAYBACK_STATE.STARTED || playbackState === PLAYBACK_STATE.BUFFERING;
  const isActive = playbackState !== PLAYBACK_STATE.STOPPED;

  const togglePlay = () => {
    setPlaybackState(isActive ? PLAYBACK_STATE.STOPPED : PLAYBACK_STATE.STARTED);
  };
  const playLabel = isConnecting ? "Se conectează…" : isActive ? "Pauză" : "Ascultă acum";

  const isUp = station.uptime?.is_up !== false;
  const listeners = station.total_listeners || 0;
  const hasLinks = !!(
    station.website ||
    station.facebook_page_id ||
    phoneUrl(station.phone) ||
    whatsappUrl(station.whatsapp)
  );

  // Two pills, two slots: desktop keeps the communal copy as the eyebrow
  // above the title; mobile gets a compact glanceable version (headphones +
  // count) in the meta cluster above the description, so nothing ever
  // truncates on narrow screens — CSS hides the slot that doesn't belong
  // to the breakpoint
  const statusPill = (
    <p className={styles.status_pill}>
      {isUp ? (
        <>
          <span className={styles.live_dot} />
          <strong>În direct</strong>
          {listeners > 0 && (
            <span className={styles.listeners_text}>
              · <strong>{roPlural(listeners, "persoană", "persoane")}</strong> ascultă
              împreună cu tine
            </span>
          )}
        </>
      ) : (
        <>
          <span className={styles.offline_dot} />
          <span className={styles.listeners_text}>Momentan indisponibil</span>
        </>
      )}
    </p>
  );

  const statusPillMobile = (
    <p className={`${styles.status_pill} ${isUp && listeners > 0 ? styles.pill_split : ""}`}>
      {isUp ? (
        <>
          <span className={styles.pill_live}>
            <span className={styles.live_dot} />
            <strong>În direct</strong>
          </span>
          {/* Always mounted: when the first fetch delivers a count, the
              open class wipes the pill open (0fr→1fr) over the fully-drawn
              content — mount-time rendering would just pop */}
          <span
            className={`${styles.listeners_reveal} ${listeners > 0 ? styles.reveal_open : ""}`}
            aria-hidden={listeners <= 0}
          >
            <span className={styles.listeners_compact}>
              <span className={styles.pill_divider} aria-hidden="true" />
              <span className={styles.hp_icon} aria-hidden="true">
                <HeadphoneIcon />
              </span>
              <strong>{listeners}</strong>
            </span>
          </span>
        </>
      ) : (
        <>
          <span className={styles.offline_dot} />
          <span className={styles.listeners_text}>Momentan indisponibil</span>
        </>
      )}
    </p>
  );

  return (
    <div className={styles.right_content}>
      {ctx.selectedStation && (
        <div className={styles.announcements_bell}>
          <StationAnnouncementsBell
            stationSlug={ctx.selectedStation.slug}
            stationTitle={ctx.selectedStation.title}
            variant="header"
          />
        </div>
      )}
      <div className={styles.station_details} data-snow-quiet="">
        <div className={styles.status_slot}>{statusPill}</div>

        <div className={styles.title_container}>
          {/* Mobile eyebrow above the logo — the phone twin of the desktop
              status_slot (hidden there, shown here) */}
          <div className={styles.status_slot_mobile}>{statusPillMobile}</div>
          <img
            src={getValidImageUrl(station.thumbnail_url)}
            {...stationThumbImgProps(station.thumbnail_url, 100)}
            alt={station.title}
            height={100}
            width={100}
            fetchPriority="high"
            onError={handleImgError}
          />
          <h1 className={styles.station_title}>{station.title}</h1>
        </div>

        {/* Rating and outbound links merged on one line, separated by a
            hairline rule. noopener without noreferrer — stations get to
            see the referral traffic. */}
        <div className={styles.rating_row}>
          {/* Reviews (the list and the form) come from the API: none in maintenance */}
          {!ctx.maintenance && (
            <StationRating
              stationId={station.id}
              stationTitle={station.title}
              stationSlug={station.slug}
              reviewsStats={station.reviews_stats}
            />
          )}
          <span className={styles.meta_links}>
            {hasLinks && !ctx.maintenance && (
              <span className={styles.rating_divider} aria-hidden="true" />
            )}
            {station.website && (
              <a
                className={styles.meta_link}
                href={withUtm(station.website)}
                target="_blank"
                rel="noopener"
              >
                <GlobeIcon />
                Site
              </a>
            )}
            {station.facebook_page_id && (
              <a
                className={styles.meta_link}
                href={`https://www.facebook.com/${station.facebook_page_id}`}
                target="_blank"
                rel="noopener"
                title={`${station.title} pe Facebook`}
              >
                <FacebookIcon />
                Facebook
              </a>
            )}
            {phoneUrl(station.phone) && (
              <a
                className={styles.meta_link}
                href={phoneUrl(station.phone)!}
                title={`Sună la ${station.title}`}
              >
                <PhoneIcon />
                {station.phone}
              </a>
            )}
            {whatsappUrl(station.whatsapp) && (
              <a
                className={styles.meta_link}
                href={whatsappUrl(station.whatsapp)!}
                target="_blank"
                rel="noopener"
                title={`Scrie la ${station.title} pe WhatsApp (${station.whatsapp})`}
              >
                <WhatsAppIcon />
                WhatsApp
              </a>
            )}
            {/* Phones: Share ends this line; wider screens have it among the
                round buttons at the top (share_in_nav) and CSS hides this one */}
            <span className={styles.share_in_links}>
              <ShareOnSocial placement="links" />
            </span>
          </span>
        </div>

        {/* Always mounted so description-less stations keep the same hero height */}
        <div className={styles.description_block}>
          <p
            ref={descRef}
            className={`${styles.station_description} ${descExpanded ? styles.desc_expanded : ""} ${descOpening ? styles.desc_opening : ""} ${descClosing ? styles.desc_closing : ""}`}
          >
            {station.description || `Ascultă ${station.title} în direct pe Radio Creștin.`}
          </p>
          {/* Fixed-height slot: overflow is only measurable after hydration,
              so the toggle fades in without pushing the actions row down */}
          <div className={styles.desc_toggle_slot}>
            {(descOverflows || descExpanded) && (
              <button
                className={styles.desc_toggle}
                onClick={toggleDesc}
                aria-expanded={descExpanded && !descClosing}
              >
                {descExpanded && !descClosing ? "Afișează mai puțin" : "Citește mai mult"}
              </button>
            )}
          </div>
        </div>

        <div className={styles.hero_actions}>
          <button
            className={styles.play_cta}
            onClick={togglePlay}
            aria-label={`${playLabel} ${station.title}`}
          >
            {/* Fixed icon slot: every state renders in the same 18px stage so
                label/icon swaps never nudge the layout */}
            <span className={styles.cta_icon} aria-hidden="true">
              {isConnecting ? (
                <span className={styles.play_spinner} />
              ) : isActive ? (
                <>
                  {/* Playing reads as a live equalizer; hover swaps in the
                      pause glyph so the click target stays explicit */}
                  <span className={styles.cta_eq}>
                    <i />
                    <i />
                    <i />
                  </span>
                  <span className={styles.cta_pause_glyph}>
                    <PauseIcon />
                  </span>
                </>
              ) : (
                <PlayIcon />
              )}
            </span>
            {playLabel}
            <SnowLedge />
          </button>
        </div>
      </div>
    </div>
  );
};

const Header = () => {
  const { ctx } = useContext(Context);
  // Only stations with a palette extracted from their logo get the color
  // wash — a neutral tint reads as a stain, so b&w-logo stations keep the
  // clean flat frame instead
  const colors = getStationColors(ctx.selectedStation?.slug);

  return (
    <header className={styles.container} data-winter-night="">
      <WinterScene page="station" />
      {colors && <StationWash primary={colors.primary} secondary={colors.secondary} />}
      <Navigation />
      <div className={styles.content_section}>
        <ContentLeft />
        <ContentRight />
      </div>
    </header>
  );
};

export default Header;
