import { useContext, useSyncExternalStore } from "react";
import { Context } from "@/context/ContextProvider";
import {
  closeNotice,
  noticeClosed,
  noticeCopy,
  subscribeNoticeClosed,
  untilTime,
} from "@/utils/maintenanceNotice";
import styles from "./styles.module.scss";

/** The page's language ("ro" on every page today). */
const pageLang = () =>
  (typeof document !== "undefined" && document.documentElement.lang.slice(0, 2)) || "ro";

/**
 * The notification shown while the API says the servers are in maintenance:
 * above the player (never over its controls), or (`floating`) in the
 * player's place on a page that has none yet. Fixed to the bottom of the
 * screen, so it never moves the page. Its close button hides it for the rest
 * of this maintenance.
 */
export default function MaintenanceNotice({ floating = false }: { floating?: boolean }) {
  const { ctx } = useContext(Context);
  const info = ctx.maintenance ?? null;
  // The server never knows it was closed: rendered open, then hidden once hydrated
  const closed = useSyncExternalStore(
    subscribeNoticeClosed,
    () => noticeClosed(info),
    () => false,
  );
  if (!info || closed) return null;

  const copy = noticeCopy(pageLang());
  const backAt = untilTime(info.until);

  return (
    <div
      className={`${styles.notice} ${floating ? styles.floating : ""}`}
      role="status"
      data-maintenance-notice
    >
      <span className={styles.icon} aria-hidden="true">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
          strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
        </svg>
      </span>
      <div className={styles.content}>
        <p className={styles.title}>{copy.title}</p>
        <p className={styles.body}>
          {copy.body}
          {backAt && ` ${copy.backBy(backAt)}`}
        </p>
      </div>
      <button
        type="button"
        className={styles.close}
        aria-label={copy.close}
        title={copy.close}
        onClick={() => closeNotice(info)}
      >
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor"
          strokeWidth="2.4" strokeLinecap="round" aria-hidden="true">
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </div>
  );
}
