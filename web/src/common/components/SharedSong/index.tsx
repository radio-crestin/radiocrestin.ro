import { useContext, useEffect, useRef, useState, type SyntheticEvent } from "react";
import styles from "./styles.module.scss";
import { Context } from "@/context/ContextProvider";
import usePlaybackState from "@/store/usePlaybackState";
import { PLAYBACK_STATE } from "@/models/enum";
import PlayIcon from "@/icons/Play";
import CloseIcon from "@/icons/CloseIcon";
import type { IStation } from "@/models/Station";
import { getValidImageUrl, stepImageFallback } from "@/utils";
import { appLink, platformOf } from "@/utils/appLink";
import { trackSharedSong } from "@/utils/posthog";
import { songYoutubeLink, type SharedSong as Song } from "@/utils/songShare";
import useSharedSong from "./useSharedSong";

// How long iOS gets to switch to the app before the App Store opens instead
const APP_OPEN_WAIT_MS = 1600;

/**
 * The song a listener shared from the apps, above the station's page: what
 * they heard and where, with the station to play here or in the app, and the
 * song to find on YouTube.
 */
export default function SharedSong() {
  const { ctx } = useContext(Context);
  const station: IStation | null = ctx.selectedStation;
  const shared = useSharedSong();
  const [dismissed, setDismissed] = useState(false);
  const cardRef = useRef<HTMLElement>(null);
  const isLoaded = shared.status === "ready";

  // The page opens on the station; the song the link is about is brought
  // into view once it has loaded.
  useEffect(() => {
    if (!isLoaded) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    cardRef.current?.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "center" });
  }, [isLoaded]);

  if (shared.status === "none" || dismissed) return null;
  if (!station || station.slug !== shared.link.stationSlug) return null;

  const dismiss = () => {
    setDismissed(true);
    trackSharedSong("dismissed", shared.link.songId, station.slug);
    window.history.replaceState(window.history.state, "", `/${station.slug}/`);
  };

  return (
    <section ref={cardRef} className={styles.card} aria-label="Melodie distribuită">
      {shared.status === "loading" ? (
        <Skeleton />
      ) : (
        <SongDetails song={shared.song} station={station} />
      )}
      <button className={styles.close} onClick={dismiss} aria-label="Închide" title="Închide">
        <CloseIcon />
      </button>
    </section>
  );
}

const Skeleton = () => (
  <div className={styles.layout} aria-busy="true">
    <div className={`${styles.artwork} ${styles.shimmer}`} />
    <div className={styles.info}>
      <span className={`${styles.line} ${styles.shimmer}`} style={{ width: "40%" }} />
      <span className={`${styles.line_big} ${styles.shimmer}`} style={{ width: "70%" }} />
      <span className={`${styles.line} ${styles.shimmer}`} style={{ width: "50%" }} />
    </div>
    <div className={styles.actions} />
  </div>
);

function SongDetails({ song, station }: { song: Song; station: IStation }) {
  useEffect(() => {
    trackSharedSong("shown", song.id, station.slug);
  }, [song.id, station.slug]);

  const onArtworkError = (e: SyntheticEvent<HTMLImageElement>) =>
    stepImageFallback(e.currentTarget, station.thumbnail_url);
  const youtube = songYoutubeLink(song.name, song.artist, song.youtubeUrl);

  return (
    <div className={styles.layout}>
      <div className={styles.artwork}>
        <img
          src={getValidImageUrl(song.artworkUrl || station.thumbnail_url)}
          alt=""
          width={132}
          height={132}
          onError={onArtworkError}
        />
      </div>
      <div className={styles.info}>
        <p className={styles.eyebrow}>
          <MusicNoteIcon />
          Melodie distribuită
        </p>
        <h2 className={styles.title}>{song.name}</h2>
        {song.artist && <p className={styles.artist}>{song.artist}</p>}
        <p className={styles.heard_on}>
          <img
            src={getValidImageUrl(station.thumbnail_url)}
            alt=""
            width={20}
            height={20}
            onError={(e) => stepImageFallback(e.currentTarget)}
          />
          <span>
            Auzită pe <strong>{station.title}</strong>
          </span>
        </p>
      </div>
      <div className={styles.actions}>
        <PlayStationButton station={station} songId={song.id} />
        <OpenInAppButton station={station} songId={song.id} />
        <a
          className={`${styles.button} ${styles.secondary}`}
          href={youtube.url}
          target="_blank"
          rel="noopener noreferrer"
          onClick={() => trackSharedSong("youtube", song.id, station.slug)}
        >
          <img src="/icons/youtube.svg" alt="" width={18} height={18} />
          {youtube.isVideo ? "Deschide pe YouTube" : "Caută pe YouTube"}
        </a>
      </div>
    </div>
  );
}

function PlayStationButton({ station, songId }: { station: IStation; songId: number }) {
  const playbackState = usePlaybackState((s) => s.playbackState);
  const setPlaybackState = usePlaybackState((s) => s.setPlaybackState);
  const isConnecting =
    playbackState === PLAYBACK_STATE.STARTED || playbackState === PLAYBACK_STATE.BUFFERING;
  const isActive = playbackState !== PLAYBACK_STATE.STOPPED;

  const toggle = () => {
    if (!isActive) trackSharedSong("play_station", songId, station.slug);
    setPlaybackState(isActive ? PLAYBACK_STATE.STOPPED : PLAYBACK_STATE.STARTED);
  };

  return (
    <button
      className={`${styles.button} ${styles.primary}`}
      onClick={toggle}
      aria-label={isActive ? `Oprește ${station.title}` : `Ascultă ${station.title}`}
    >
      <span className={styles.icon_slot} aria-hidden="true">
        {isConnecting ? <span className={styles.spinner} /> : isActive ? <PauseIcon /> : <PlayIcon />}
      </span>
      {isConnecting ? "Se conectează…" : isActive ? "Pauză" : "Ascultă postul"}
    </button>
  );
}

function OpenInAppButton({ station, songId }: { station: IStation; songId: number }) {
  const [link, setLink] = useState(() => appLink(station.slug, "other"));
  const fallbackTimer = useRef<number | undefined>(undefined);

  // The platform is known only in the browser; the server renders the
  // computer's link, which the phone's replaces after hydration
  useEffect(() => {
    setLink(appLink(station.slug, platformOf(navigator.userAgent, navigator.maxTouchPoints)));
  }, [station.slug]);

  useEffect(() => {
    const cancel = () => window.clearTimeout(fallbackTimer.current);
    document.addEventListener("visibilitychange", cancel);
    window.addEventListener("pagehide", cancel);
    return () => {
      cancel();
      document.removeEventListener("visibilitychange", cancel);
      window.removeEventListener("pagehide", cancel);
    };
  }, []);

  const onClick = () => {
    trackSharedSong("open_app", songId, station.slug);
    const store = link.storeFallback;
    if (!store) return;
    // The app took over when the page went to the background; still here,
    // the app is missing, so the store opens
    window.clearTimeout(fallbackTimer.current);
    fallbackTimer.current = window.setTimeout(() => {
      if (document.visibilityState === "visible") window.location.href = store;
    }, APP_OPEN_WAIT_MS);
  };

  return (
    <a className={`${styles.button} ${styles.secondary}`} href={link.href} onClick={onClick}>
      <PhoneIcon />
      Deschide în aplicație
    </a>
  );
}

const PauseIcon = () => (
  <svg width={18} height={18} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M7 5.5c0-.83.67-1.5 1.5-1.5h1c.83 0 1.5.67 1.5 1.5v13c0 .83-.67 1.5-1.5 1.5h-1A1.5 1.5 0 0 1 7 18.5v-13zM13 5.5c0-.83.67-1.5 1.5-1.5h1c.83 0 1.5.67 1.5 1.5v13c0 .83-.67 1.5-1.5 1.5h-1a1.5 1.5 0 0 1-1.5-1.5v-13z" />
  </svg>
);

const PhoneIcon = () => (
  <svg width={18} height={18} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect x="6" y="2" width="12" height="20" rx="2.5" />
    <line x1="11" y1="18" x2="13" y2="18" />
  </svg>
);

const MusicNoteIcon = () => (
  <svg width={14} height={14} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M12 3v10.55A4 4 0 1 0 14 17V7h4V3h-6z" />
  </svg>
);
