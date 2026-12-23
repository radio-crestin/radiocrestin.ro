import type { IStation } from "@/models/Station";
import Bar from "./Bar";
import { formatNumber } from "./chart";
import styles from "./styles.module.scss";

export interface ICategory {
  slug: string;
  name: string;
  station_ids: number[];
}

/** The listeners now of each category of stations, the most listened first. */
export default function Categories({
  categories,
  stations,
  isLive,
}: {
  categories: ICategory[];
  stations: IStation[];
  isLive: boolean;
}) {
  const byId = new Map(stations.map((station) => [station.id, station]));
  const sum = (ids: number[], key: "total_listeners" | "radio_crestin_listeners") =>
    ids.reduce((total, id) => total + (byId.get(id)?.[key] || 0), 0);
  const rows = categories
    .map((category) => ({
      ...category,
      total: sum(category.station_ids, "total_listeners"),
      ours: sum(category.station_ids, "radio_crestin_listeners"),
    }))
    .sort((a, b) => b.total - a.total);
  const most = Math.max(...rows.map((row) => row.total));

  return (
    <ul className={styles.categories}>
      {rows.map((row) => (
        <li key={row.slug}>
          <span>{row.name}</span>
          <Bar total={row.total} ours={row.ours} most={most} />
          <strong>{isLive ? formatNumber(row.total) : "…"}</strong>
        </li>
      ))}
    </ul>
  );
}
