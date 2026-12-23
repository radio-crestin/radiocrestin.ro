import type { IStation } from "@/models/Station";
import { formatNumber } from "./chart";
import CrowdMap from "./CrowdMap";
import styles from "./styles.module.scss";

export interface ILiveListeners {
  total: number;
  /** Those of them on the website or in the app; the rest are the ones the stations' servers report. */
  ours: number;
}

/** How many listen now, and all of them around their stations. */
export default function ListenersNow({
  live,
  waiting,
  stations,
}: {
  live: ILiveListeners | null;
  /** The listeners now are on their way (else they won't come: a maintenance). */
  waiting: boolean;
  stations: IStation[];
}) {
  if (!live && !waiting) {
    return (
      <div className={styles.live_away}>
        <h1>Câți oameni ascultă acum?</h1>
        <p>Numărul revine după mentenanță.</p>
      </div>
    );
  }
  return (
    <div className={styles.live}>
      <div className={styles.live_text}>
        <h1>Câți oameni ascultă acum?</h1>
        <p className={styles.live_total}>
          {live ? formatNumber(live.total) : <span className={styles.live_wait} />}
        </p>
        <p className={styles.key_ours}>
          <strong>{live ? formatNumber(live.ours) : "…"}</strong> prin Radio Creștin
        </p>
        <p className={styles.key_direct}>
          <strong>{live ? formatNumber(live.total - live.ours) : "…"}</strong> direct de la posturi
        </p>
        <p className={styles.live_note}>Fiecare punct e un om care ascultă.</p>
      </div>
      <CrowdMap stations={stations} />
    </div>
  );
}
