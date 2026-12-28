import { useContext } from "react";

import styles from "./styles.module.scss";
import { Context } from "@/context/ContextProvider";
import NavMenu from "@/components/NavMenu";
import { SnowLedge, WinterScene } from "@/components/Winter";
import HeadphoneIcon from "@/icons/Headphone";
import PlayIcon from "@/icons/Play";
import { getValidImageUrl, roPlural, stationThumbSmallImgProps, stepImageFallback } from "@/utils";
import usePlayer from "@/store/usePlayer";
import { openStationWindowInGesture } from "@/utils/httpStreamPopup";
import type { IStation } from "@/models/Station";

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
    <NavMenu />
  </nav>
);

// The live panel always features the same three flagship stations (the
// perennial top-3 by listeners), so the first paint matches the final layout
// and the static build links to the strongest station pages. Live song and
// listener data streams into the rows once the first metadata fetch lands.
const FEATURED_SLUGS = ["radio-gosen", "rve-suceava", "radio-micul-samaritean"];

const HeaderHomepage = () => {
  const { ctx, setCtx } = useContext(Context);
  const stations: IStation[] = ctx.stations || [];

  const totalListeners = stations.reduce(
    (sum: number, s: IStation) => sum + (s.total_listeners || 0),
    0,
  );

  // Build data ships with listeners zeroed and song names blanked — until the
  // first client fetch arrives the rows show skeleton placeholders.
  const hasLiveData = totalListeners > 0;
  // In maintenance no live data comes: the rows say "În direct" instead
  const showSkeletons = !hasLiveData && !ctx.maintenance;

  const liveStations = FEATURED_SLUGS.map((slug) =>
    stations.find((s: IStation) => s.slug === slug),
  ).filter(Boolean) as IStation[];

  // Backfill in the unlikely case a featured station disappears from the API
  if (liveStations.length < 3) {
    for (const station of stations) {
      if (liveStations.length >= 3) break;
      if (!liveStations.some((s) => s.slug === station.slug)) {
        liveStations.push(station);
      }
    }
  }

  const playStation = (station: IStation) => {
    // Hero picks come from the featured trio, not the favourites strip
    usePlayer.getState().setPlaybackSource("all");
    // Inside the click: a plain-http stream's window may only open now
    openStationWindowInGesture(station, !!ctx.maintenance);
    setCtx({ selectedStation: station });
    window.history.pushState(null, "", `/${station.slug}/`);
  };

  // Baked into the static HTML so the primary CTA is a real crawlable link
  // (and still works before hydration by navigating to the station page).
  const topStation = liveStations[0];

  const scrollToStations = () => {
    const target = document.querySelector(
      '[data-info="stations-section"]',
    ) as HTMLElement | null;
    if (target) {
      window.scrollTo({ top: target.offsetTop - 90, behavior: "smooth" });
    }
  };

  return (
    <header className={styles.container} data-winter-night="">
      <WinterScene page="home" />
      <div className={styles.decor} aria-hidden="true" />
      <Navigation />
      <div className={styles.hero}>
        <div className={styles.hero_left} data-snow-quiet="">
          {/* Fixed-height slot: stays empty until the first live fetch lands, so
              the badge fades in without ever moving the title below */}
          <div className={styles.eyebrow_slot}>
            {hasLiveData && (
              <p className={styles.eyebrow}>
                <span className={styles.live_dot} />
                <span>
                  <strong>{roPlural(totalListeners, "persoană", "persoane")}</strong> ascultă chiar
                  acum
                </span>
              </p>
            )}
          </div>
          <h1 className={styles.title}>
            Ascultă <span className={styles.title_accent}>posturi creștine</span> online
          </h1>
          <p className={styles.subtitle}>
            Muzică creștină, predici și emisiuni pentru toată familia. Ascultă gratuit{" "}
            <strong>{roPlural(stations.length, "post de radio", "posturi de radio")}</strong> într-un
            singur loc.
          </p>
          <div className={styles.cta_row}>
            <a
              className={styles.cta_primary}
              href={topStation ? `/${topStation.slug}/` : "/"}
              onClick={(e) => {
                if (!topStation) return;
                e.preventDefault();
                playStation(topStation);
              }}
            >
              <PlayIcon />
              Ascultă acum
              <SnowLedge />
            </a>
            <button className={styles.cta_secondary} onClick={scrollToStations}>
              Vezi toate posturile
              <SnowLedge />
            </button>
          </div>
        </div>
        <aside className={styles.hero_right}>
          <div className={styles.live_card}>
            <SnowLedge />
            <div className={styles.live_card_header}>
              <span className={styles.live_dot} />
              <span>Se ascultă acum</span>
            </div>
            <div className={styles.live_list}>
              {liveStations.map((station) => (
                <a
                  key={station.slug}
                  href={`/${station.slug}/`}
                  className={styles.live_item}
                  draggable={false}
                  onClick={(e) => {
                    e.preventDefault();
                    playStation(station);
                  }}
                >
                  <span className={styles.live_thumb}>
                    <img
                      src={getValidImageUrl(station.thumbnail_url)}
                      {...stationThumbSmallImgProps(station.thumbnail_url, "52px")}
                      alt={`${station.title} | radiocrestin.ro`}
                      width={52}
                      height={52}
                      loading={"eager"}
                      onError={(e) => stepImageFallback(e.currentTarget)}
                    />
                    <span className={styles.thumb_play} aria-hidden="true">
                      <PlayIcon size={16} />
                    </span>
                  </span>
                  <div className={styles.live_item_info}>
                    <p className={styles.live_item_name}>{station.title}</p>
                    <p className={styles.live_item_song}>
                      {showSkeletons ? (
                        <span className={styles.skeleton_line} />
                      ) : station.now_playing?.song?.name ? (
                        <>
                          {station.now_playing.song.name}
                          {station.now_playing.song.artist?.name &&
                            ` · ${station.now_playing.song.artist.name}`}
                        </>
                      ) : (
                        "În direct"
                      )}
                    </p>
                  </div>
                  {showSkeletons ? (
                    <span className={styles.skeleton_chip} />
                  ) : (
                    (station.total_listeners || 0) > 0 && (
                      <span className={styles.live_item_listeners}>
                        {station.total_listeners}
                        <HeadphoneIcon />
                      </span>
                    )
                  )}
                </a>
              ))}
            </div>
          </div>
        </aside>
      </div>
    </header>
  );
};

export default HeaderHomepage;
