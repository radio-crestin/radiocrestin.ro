import { useState, type ReactNode } from "react";
import { RadioIcon } from "@/components/Contact/icons";
import contactStyles from "@/components/Contact/styles.module.scss";
import { OWNER_COPY } from "./copy";
import styles from "./owner.module.scss";

interface Props {
  /** `station-12`, `new-0`: the card's ids derive from it. */
  id: string;
  title: string;
  /** The logo beside the title ("" for none yet). */
  logoUrl: string;
  /** Null when it can't close (an owner's only station). */
  open: boolean | null;
  onToggle: () => void;
  /** Some field inside has an error: said on the closed card. */
  invalid: boolean;
  /** Buttons at the right of the header (remove a new station). */
  actions?: ReactNode;
  children: ReactNode;
}

/** One station on an owner's page: its logo and name as the header, opening onto its fields. */
export default function StationCard({ id, title, logoUrl, open, onToggle, invalid, actions, children }: Props) {
  const bodyId = `${id}-fields`;
  const isOpen = open !== false;
  // A logo that doesn't load shows the radio icon, as a station without one.
  const [brokenLogo, setBrokenLogo] = useState("");
  const heading = (
    <>
      <span className={styles.card_logo} aria-hidden="true">
        {logoUrl && brokenLogo !== logoUrl ? (
          <img src={logoUrl} alt="" width={48} height={48} onError={() => setBrokenLogo(logoUrl)} />
        ) : (
          <RadioIcon />
        )}
      </span>
      <span className={styles.card_title}>
        {title}
        {invalid && !isOpen && <span className={styles.card_alert}>{OWNER_COPY.card.hasErrors}</span>}
      </span>
    </>
  );
  return (
    <div className={styles.card} data-invalid={invalid ? "" : undefined}>
      <div className={styles.card_head}>
        {open === null ? (
          <div className={styles.card_heading}>{heading}</div>
        ) : (
          <button
            type="button"
            className={styles.card_heading}
            aria-expanded={isOpen}
            aria-controls={bodyId}
            onClick={onToggle}
          >
            {heading}
            <svg className={styles.chevron} viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
              <path d="m6 9 6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        )}
        {actions}
      </div>
      {isOpen && (
        <div id={bodyId} className={`${contactStyles.fields} ${styles.card_body}`}>
          {children}
        </div>
      )}
    </div>
  );
}
