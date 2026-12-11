// One station on an owner's page: an open card with its fields and, at its bottom-right, the red "Eliminați
// stația"; once removed, a slim grey card with the way back.
import { useState, type ReactNode } from "react";
import { RadioIcon } from "@/components/Contact/icons";
import { fieldId } from "./FormField";
import styles from "./form.module.scss";

const TrashIcon = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
  </svg>
);

interface Props {
  /** `station-12`, `new-0`: the remove button's id derives from it. */
  id: string;
  /** A small tag over the fields ("Stație nouă"). */
  tag?: string;
  /** Some field inside has an error. */
  invalid: boolean;
  /** The remove button: none for an owner's only station. */
  remove?: { label: string; ariaLabel: string; onRemove: () => void };
  children: ReactNode;
}

export default function StationCard({ id, tag, invalid, remove, children }: Props) {
  return (
    <article className={styles.sc} data-invalid={invalid ? "" : undefined}>
      {tag && <p className={styles.sc_tag}>{tag}</p>}
      {children}
      {remove && (
        <div className={styles.sc_foot}>
          <button
            type="button"
            id={fieldId(`${id}-remove`)}
            className={styles.remove}
            aria-label={remove.ariaLabel}
            onClick={remove.onRemove}
          >
            <TrashIcon />
            {remove.label}
          </button>
        </div>
      )}
    </article>
  );
}

interface RemovedProps {
  id: string;
  title: string;
  logoUrl: string;
  note: string;
  undo: { label: string; ariaLabel: string; onUndo: () => void };
}

/** A station to take out: its grey logo, its struck name, what will happen, and "Anulați eliminarea". */
export function RemovedStationCard({ id, title, logoUrl, note, undo }: RemovedProps) {
  const [broken, setBroken] = useState("");
  return (
    <article className={`${styles.sc} ${styles.removed}`}>
      <span className={styles.removed_logo} aria-hidden="true">
        {logoUrl && broken !== logoUrl ? (
          <img src={logoUrl} alt="" width={48} height={48} onError={() => setBroken(logoUrl)} />
        ) : (
          <RadioIcon />
        )}
      </span>
      <div>
        <b>{title}</b>
        <span>{note}</span>
      </div>
      <button
        type="button"
        id={fieldId(`${id}-undo`)}
        className={`${styles.btn} ${styles.btn_small}`}
        aria-label={undo.ariaLabel}
        onClick={undo.onUndo}
      >
        {undo.label}
      </button>
    </article>
  );
}
