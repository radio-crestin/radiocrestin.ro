import { useContext, useEffect } from "react";
import { ToastContainer } from "react-toastify";
import FooterLinks from "@/components/FooterLinks";
import MaintenanceNotice from "@/components/MaintenanceNotice";
import NavMenu from "@/components/NavMenu";
import NoInternetConnection from "@/components/NoInternetConnection";
import Categories, { type ICategory } from "@/components/Statistics/Categories";
import HoursDial from "@/components/Statistics/HoursDial";
import ListenersNow from "@/components/Statistics/ListenersNow";
import StationsTable from "@/components/Statistics/StationsTable";
import TopSongs from "@/components/Statistics/TopSongs";
import { formatNumber } from "@/components/Statistics/chart";
import styles from "@/components/Statistics/styles.module.scss";
import useDays from "@/components/Statistics/useDays";
import { ContextProvider, Context } from "@/context/ContextProvider";
import useUpdateContextMetadata from "@/hooks/useUpdateStationsMetadata";
import type { IStation } from "@/models/Station";
import type { IMaintenance } from "@/services/maintenance";
import { roPlural } from "@/utils";
import { initPostHog } from "@/utils/posthog";

/** The songs are counted on this many stations, the most listened now. */
const SONG_STATIONS = 20;

const sum = (values: (number | null | undefined)[]) => values.reduce<number>((total, n) => total + (n || 0), 0);

function StatisticiContent({ categories }: { categories: ICategory[] }) {
  const { ctx } = useContext(Context);
  const stations: IStation[] = ctx.stations || [];
  useUpdateContextMetadata();

  useEffect(() => {
    initPostHog();
  }, []);

  // The build ships the stations without listeners (cleanStationsMetadata)
  const total = sum(stations.map((station) => station.total_listeners));
  const isLive = total > 0;
  const live = isLive ? { total, ours: sum(stations.map((station) => station.radio_crestin_listeners)) } : null;
  const direct = live && live.total - live.ours;
  const { hour, days, failed } = useDays(isLive);

  const peak = days && Math.max(...days.yesterday.map((listeners) => listeners ?? 0));
  const reviews = sum(stations.map((station) => station.reviews_stats?.number_of_reviews));
  const stars = sum(
    stations.map((station) => station.reviews_stats?.number_of_reviews * station.reviews_stats?.average_rating),
  );
  const mostListened = isLive
    ? [...stations]
        .sort((a, b) => (b.total_listeners || 0) - (a.total_listeners || 0))
        .slice(0, SONG_STATIONS)
        .map((station) => station.slug)
    : null;

  return (
    <NoInternetConnection>
      <header className={styles.panel}>
        <nav className={styles.nav}>
          <a href="/" className={styles.logo}>
            <img src="/images/radiocrestin_logo.png" alt="Sigla Radio Creștin" width={40} height={40} />
            <span>Radio Creștin</span>
          </a>
          <NavMenu />
        </nav>
        <ListenersNow live={live} waiting={!ctx.maintenance} stations={stations} />
      </header>

      <main className={styles.content}>
        {(!ctx.maintenance || days) && (
          <section>
            <h2>Azi și ieri, oră cu oră</h2>
            <p className={styles.intro}>Câți ascultă direct de la posturi. Orele sunt cele din România.</p>
            <HoursDial hour={hour} direct={direct} days={days} failed={failed} />
          </section>
        )}

        {!ctx.maintenance && (
          <section className={styles.now}>
            <div>
              <h2>Ce se ascultă acum</h2>
              <p className={styles.intro}>Un post poate fi în mai multe categorii.</p>
              <Categories categories={categories} stations={stations} isLive={isLive} />
            </div>
            <dl className={styles.totals}>
              <Total
                value={isLive ? formatNumber(stations.filter((station) => station.total_listeners > 0).length) : "…"}
                label={`din ${roPlural(stations.length, "post", "posturi")} au ascultători acum`}
              />
              <Total
                value={peak ? formatNumber(peak) : failed ? "–" : "…"}
                label={`cei mai mulți ieri, direct de la posturi${
                  peak ? `, la ora ${days!.yesterday.indexOf(peak) % 24}` : ""
                }`}
              />
              {reviews > 0 && (
                <Total
                  value={(stars / reviews).toFixed(1).replace(".", ",")}
                  label={`nota medie, din ${roPlural(reviews, "recenzie", "recenzii")}`}
                />
              )}
            </dl>
          </section>
        )}

        <section id="posturi">
          <h2>Cele mai ascultate posturi</h2>
          <StationsTable stations={stations} isLive={isLive} showRating={!ctx.maintenance} />
        </section>

        {!ctx.maintenance && (
          <section>
            <h2>Cele mai difuzate melodii de ieri</h2>
            <p className={styles.intro}>
              Pe câte dintre cele mai ascultate {SONG_STATIONS} de posturi s-au auzit și de câte ori.
            </p>
            <TopSongs stations={mostListened} />
          </section>
        )}

        <section className={styles.method}>
          <h2>Cum numărăm</h2>
          <p>
            Adunăm ascultătorii pe care îi raportează serverele posturilor („direct de la posturi”) cu cei care ascultă
            prin Radio Creștin, adică pe site-ul radiocrestin.ro și în aplicație. Un post fără cifre nu ne spune câți îl
            ascultă.
          </p>
          <p>
            Pentru cei care ascultă prin Radio Creștin avem doar numărul de acum, așa că graficul pe ore îi arată numai
            pe ceilalți.
          </p>
        </section>
      </main>

      <FooterLinks />
      <MaintenanceNotice floating />
      <ToastContainer />
    </NoInternetConnection>
  );
}

function Total({ value, label }: { value: string; label: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

export default function StatisticiApp({
  stations,
  categories,
  maintenance = null,
}: {
  stations: IStation[];
  categories: ICategory[];
  /** Set when the API was in maintenance at build time (the page renders in maintenance mode). */
  maintenance?: IMaintenance | null;
}) {
  return (
    <ContextProvider initialState={{ stations, favouriteStations: [], maintenance }}>
      <StatisticiContent categories={categories} />
    </ContextProvider>
  );
}
