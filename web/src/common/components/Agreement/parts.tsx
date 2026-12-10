// The pieces both agreement forms share: a single party's (SingleForm) and a station owner's (OwnerForm).
import React from "react";
import { inputId } from "@/components/Contact/Field";
import { fill } from "@/components/Contact/copyText";
import type { Errors, FieldError } from "@/components/Contact/schema";
import contactStyles from "@/components/Contact/styles.module.scss";
import type { AgreementConsent } from "@/services/agreement";
import { AGREEMENT_COPY as COPY, PRIVACY_PATH } from "./copy";
import { consentErrorKey } from "./fields";
import styles from "./styles.module.scss";

export type Banner = keyof typeof COPY.banners;

export const NONE: ReadonlySet<string> = new Set();

export function errorText(error: FieldError): string {
  return fill(COPY.errors[error.code] ?? COPY.errors.required, error.params);
}

// Our own logo stands in for a station without artwork: it is not the station's.
export const isOwnArtwork = (url: string) => Boolean(url) && !url.includes("/images/radiocrestin_logo");

/** The same date on the server and in the browser (no hydration mismatch): Romania's calendar day. */
export const formatDate = (iso: string) =>
  new Date(iso).toLocaleDateString("ro-RO", { day: "numeric", month: "long", year: "numeric", timeZone: "Europe/Bucharest" });

/** Scrolls a field into view and focuses it. */
export function focusField(name: string) {
  const element = document.getElementById(inputId(name));
  element?.scrollIntoView({ behavior: "smooth", block: "center" });
  element?.focus({ preventScroll: true });
}

/** The name of the field the user just left (an input, a text area, a list). */
export function leftField(event: React.FocusEvent<HTMLFormElement>): string {
  const target = event.target as EventTarget;
  const isField =
    target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement;
  return isField ? target.name : "";
}

export function SectionHead({ step, id, title, hint }: { step: number; id: string; title: string; hint?: string }) {
  return (
    <div className={contactStyles.section_head}>
      <span className={contactStyles.step} aria-hidden="true">
        {step}
      </span>
      <div>
        <h2 className={contactStyles.section_title} id={id}>
          {title}
        </h2>
        {hint && <p className={contactStyles.section_hint}>{hint}</p>}
      </div>
    </div>
  );
}

export function BannerAlert({ banner }: { banner: Banner | null }) {
  if (!banner) return null;
  return (
    <div className={contactStyles.banner} role="alert">
      {fill(COPY.banners[banner], { email: COPY.contactEmail })}
    </div>
  );
}

/** The confirmations to tick, each with its error. */
export function Consents(props: {
  consents: readonly AgreementConsent[];
  ticked: ReadonlySet<string>;
  errors: Errors;
  onToggle: (key: string) => void;
}) {
  const { consents, ticked, errors, onToggle } = props;
  return (
    <div className={`${styles.consents} ${styles.after_notes}`}>
      {consents.map((consent) => {
        const errorKey = consentErrorKey(consent.key);
        const error = errors[errorKey];
        return (
          <div key={consent.key} className={contactStyles.field} data-invalid={error ? "" : undefined}>
            <label className={`${contactStyles.choice} ${styles.consent}`}>
              <input
                type="checkbox"
                id={inputId(errorKey)}
                checked={ticked.has(consent.key)}
                aria-invalid={error ? true : undefined}
                aria-describedby={error ? `${inputId(errorKey)}-error` : undefined}
                onChange={() => onToggle(consent.key)}
              />
              <span className={contactStyles.choice_text}>{consent.text}</span>
            </label>
            {error && (
              <p className={contactStyles.error} id={`${inputId(errorKey)}-error`} role="alert">
                {errorText(error)}
              </p>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function TermsLinks({ termsPath, termsName }: { termsPath: string; termsName: string }) {
  return (
    <p className={styles.terms_links}>
      <a href={termsPath} target="_blank" rel="noopener">
        {termsName}
      </a>
      {" · "}
      <a href={PRIVACY_PATH} target="_blank" rel="noopener">
        {COPY.privacy.policy}
      </a>
    </p>
  );
}

/** On top of a removal request: what it does, and the way back to the update. */
export function RemovalNotice({ title, intro, back, onBack }: { title: string; intro: string; back: string; onBack: () => void }) {
  return (
    <section className={`${contactStyles.section} ${styles.removal}`} aria-labelledby="agreement-removal">
      <h2 className={contactStyles.section_title} id="agreement-removal">
        {title}
      </h2>
      <p className={contactStyles.section_hint}>{intro}</p>
      <button type="button" className={styles.link_button} onClick={onBack}>
        ‹ {back}
      </button>
    </section>
  );
}

/** Under the form while updating: asking to be removed is possible, but not the page's purpose. */
export function RemovalAsk({ ask, link, onAsk }: { ask: string; link: string; onAsk: () => void }) {
  return (
    <p className={`${contactStyles.privacy} ${styles.removal_ask}`}>
      {ask}{" "}
      <button type="button" className={styles.link_button} onClick={onAsk}>
        {link}
      </button>
    </p>
  );
}

export function SubmitButton({ sending, label }: { sending: boolean; label: string }) {
  return (
    <button type="submit" className={contactStyles.submit} disabled={sending}>
      {sending && <span className={contactStyles.spinner} aria-hidden="true" />}
      {sending ? COPY.submit.sending : label}
    </button>
  );
}
