import styles from "./styles.module.scss";

/** Listeners as a bar, ours first, in the map's two colours; `most` is the listeners of a full one. */
export default function Bar({ total, ours, most }: { total: number; ours: number; most: number }) {
  const width = (listeners: number) => ({ width: `${(listeners / Math.max(1, most)) * 100}%` });
  return (
    <span className={styles.bar} aria-hidden="true">
      {ours > 0 && <span className={styles.bar_ours} style={width(ours)} />}
      {total > ours && <span className={styles.bar_direct} style={width(total - ours)} />}
    </span>
  );
}
