import { useContext } from "react";
import { Context } from "@/context/ContextProvider";
import { maintenanceNotice } from "@/services/maintenance";
import styles from "./styles.module.scss";

/** The page's language ("ro" on every page today), for the API's `messages`. */
const pageLang = () =>
  (typeof document !== "undefined" && document.documentElement.lang.slice(0, 2)) || "ro";

/**
 * The calm note shown while the API says the servers are in maintenance:
 * above the player, or (`floating`) in the player's place on a page that has
 * none yet. Fixed to the bottom of the screen, so it never moves the page.
 */
export default function MaintenanceNotice({ floating = false }: { floating?: boolean }) {
  const { ctx } = useContext(Context);
  if (!ctx.maintenance) return null;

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
      <p className={styles.text}>{maintenanceNotice(ctx.maintenance, pageLang())}</p>
    </div>
  );
}
