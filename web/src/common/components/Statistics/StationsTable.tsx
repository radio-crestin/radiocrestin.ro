import { useState } from "react";
import type { IStation } from "@/models/Station";
import Star from "@/icons/Star";
import { getValidImageUrl, stationThumbSmallImgProps, stepImageFallback } from "@/utils";
import Bar from "./Bar";
import { formatNumber } from "./chart";
import styles from "./styles.module.scss";

const SORTS = {
  now: (station: IStation) => station.total_listeners || 0,
  ours: (station: IStation) => station.radio_crestin_listeners || 0,
  reviews: (station: IStation) => station.reviews_stats?.number_of_reviews || 0,
};
type SortKey = keyof typeof SORTS;

const SHOWN_FIRST = 20;

/** What a station plays now; the build ships the songs' names empty (cleanStationsMetadata). */
const playing = (station: IStation) => {
  if (station.uptime?.is_up === false) return "Post posibil indisponibil";
  const song = station.now_playing?.song;
  return [song?.name, song?.artist?.name].filter(Boolean).join(", ") || "În direct";
};

/** Every station with what it plays, its listeners now and its reviews, the most listened first. */
export default function StationsTable({
  stations,
  isLive,
  showRating,
}: {
  stations: IStation[];
  /** The listeners now have arrived; until then the reviews give the order. */
  isLive: boolean;
  showRating: boolean;
}) {
  const [chosen, setChosen] = useState<SortKey>("now");
  const [expanded, setExpanded] = useState(false);
  const sort = isLive ? chosen : "reviews";

  const sorted = [...stations].sort(
    (a, b) => SORTS[sort](b) - SORTS[sort](a) || SORTS.now(b) - SORTS.now(a) || SORTS.reviews(b) - SORTS.reviews(a),
  );
  const most = Math.max(...stations.map(SORTS.now));
  // Null when neither the station's server nor we count anyone
  const shown = (listeners: number | null | undefined) =>
    isLive && listeners != null ? formatNumber(listeners) : "–";

  const sortable = (key: SortKey, label: string, className: string) => (
    <th scope="col" className={className} aria-sort={isLive && sort === key ? "descending" : undefined}>
      <button type="button" onClick={() => setChosen(key)}>
        {label}
      </button>
    </th>
  );

  return (
    <>
      <table className={styles.stations}>
        <thead>
          <tr>
            <th scope="col" className={styles.col_rank}>
              <span className={styles.hidden}>Locul</span>
            </th>
            <th scope="col" className={styles.col_station}>
              Postul
            </th>
            <th scope="col" className={styles.col_bar} aria-hidden="true" />
            {sortable("now", "Acum", styles.col_now)}
            {sortable("ours", "Prin Radio Creștin", styles.col_ours)}
            {showRating && sortable("reviews", "Recenzii", styles.col_reviews)}
          </tr>
        </thead>
        <tbody>
          {(expanded ? sorted : sorted.slice(0, SHOWN_FIRST)).map((station, i) => (
            <tr key={station.id}>
              <td className={styles.col_rank}>{i + 1}</td>
              <th scope="row" className={styles.col_station}>
                <a href={`/${station.slug}/`}>
                  <img
                    src={getValidImageUrl(station.thumbnail_url)}
                    {...stationThumbSmallImgProps(station.thumbnail_url, "44px")}
                    alt=""
                    width={44}
                    height={44}
                    loading="lazy"
                    onError={(e) => stepImageFallback(e.currentTarget)}
                  />
                  <span>
                    <span className={styles.station_name}>{station.title}</span>
                    <span className={styles.station_song}>{isLive && playing(station)}</span>
                  </span>
                </a>
              </th>
              <td className={styles.col_bar} aria-hidden="true">
                <Bar total={SORTS.now(station)} ours={SORTS.ours(station)} most={most} />
              </td>
              <td className={styles.col_now}>{shown(station.total_listeners)}</td>
              <td className={styles.col_ours}>{shown(station.radio_crestin_listeners)}</td>
              {showRating && (
                <td className={styles.col_reviews}>
                  {station.reviews_stats?.average_rating > 0 ? (
                    <span className={styles.rating}>
                      <Star fillWidth={1} height={12} />
                      {station.reviews_stats.average_rating.toFixed(1).replace(".", ",")}
                      <span>({formatNumber(station.reviews_stats.number_of_reviews)})</span>
                    </span>
                  ) : (
                    "–"
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      {stations.length > SHOWN_FIRST && !expanded && (
        <button type="button" className={styles.more} onClick={() => setExpanded(true)}>
          Vezi toate cele {stations.length} de posturi
        </button>
      )}
    </>
  );
}
