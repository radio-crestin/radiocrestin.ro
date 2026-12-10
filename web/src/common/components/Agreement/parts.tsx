// The pieces both agreement forms share (a single party's SingleForm and a station owner's OwnerForm), drawn as
// the approved mock-up draws them: a section's title outside its card, the checkboxes, the save block.
import React, { type ReactNode } from "react";
import { fill } from "@/components/Contact/copyText";
import type { Errors, FieldDef, FieldError } from "@/components/Contact/schema";
import type { AgreementConsent } from "@/services/agreement";
import { AGREEMENT_COPY as COPY, PRIVACY_PATH } from "./copy";
import { consentErrorKey } from "./fields";
import { fieldId } from "./FormField";
import styles from "./form.module.scss";

export type Banner = keyof typeof COPY.banners;

export const NONE: ReadonlySet<string> = new Set();

export function errorText(error: FieldError): string {
  return fill(COPY.errors[error.code] ?? COPY.errors.required, error.params);
}

/** A field's error as the form says it: a stream's address and an unchosen choice have their own words. */
export function shownError(field: FieldDef, error: FieldError | undefined): string | undefined {
  if (!error) return undefined;
  if (field.name === "stream_url" && error.code === "invalid_url") return errorText({ code: "invalid_stream_url" });
  if (field.type === "choice" && error.code === "required") return errorText({ code: "invalid_choice" });
  return errorText(error);
}

/** The banner of a failed save; the one about the form's errors goes once they are fixed. */
export const bannerShown = (banner: Banner | null, errors: Errors): Banner | null =>
  (banner === "invalid" || banner === "consents") && !Object.keys(errors).length ? null : banner;

// Our own logo stands in for a station without artwork: it is not the station's.
export const isOwnArtwork = (url: string) => Boolean(url) && !url.includes("/images/radiocrestin_logo");

/** The same date on the server and in the browser (no hydration mismatch): Romania's calendar day. */
export const formatDate = (iso: string) =>
  new Date(iso).toLocaleDateString("ro-RO", { day: "numeric", month: "long", year: "numeric", timeZone: "Europe/Bucharest" });

/** Scrolls a field (or a button named like one) into view and focuses it. */
export function focusField(name: string) {
  const element = document.getElementById(fieldId(name));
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

/** A part of the form: its title and one line outside, then what it holds (usually a Card). */
export function Section({ id, title, hint, children }: { id: string; title: string; hint?: ReactNode; children: ReactNode }) {
  const headingId = `agreement-section-${id}`;
  return (
    <section aria-labelledby={headingId}>
      <div className={styles.head}>
        <h2 id={headingId}>{title}</h2>
        {hint && <p>{hint}</p>}
      </div>
      {children}
    </section>
  );
}

/** A section's fields, two to a row where they belong together; `foot` is a quiet line under them. */
export function Card({ foot, children }: { foot?: string; children: ReactNode }) {
  return (
    <div className={styles.card}>
      <div className={styles.card_body}>{children}</div>
      {foot && <div className={styles.card_foot}>{foot}</div>}
    </div>
  );
}

export const Grid = ({ children }: { children: ReactNode }) => <div className={styles.grid}>{children}</div>;

/** A checkbox in a row that clicks as a whole. */
export function Check(props: {
  id?: string;
  name?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  invalid?: boolean;
  describedBy?: string;
  small?: boolean;
  children: ReactNode;
}) {
  const { id, name, checked, onChange, invalid, describedBy, small, children } = props;
  return (
    <label className={`${styles.choice} ${small ? styles.choice_small : ""}`}>
      <input
        type="checkbox"
        className={styles.cb}
        id={id}
        name={name}
        checked={checked}
        aria-invalid={invalid ? true : undefined}
        aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span>{children}</span>
    </label>
  );
}

/** A confirmation's text from the API, with the terms and the privacy policy it names as links. */
export function ConsentText({ text, termsPath, termsName }: { text: string; termsPath: string; termsName: string }) {
  const links: Record<string, string> = { [termsName]: termsPath, [COPY.privacy.policy]: PRIVACY_PATH };
  const names = Object.keys(links).map((name) => name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  return (
    <>
      {text.split(new RegExp(`(${names.join("|")})`)).map((part, index) =>
        links[part] ? (
          <a key={index} href={links[part]} target="_blank" rel="noopener">
            {part}
          </a>
        ) : (
          <React.Fragment key={index}>{part}</React.Fragment>
        ),
      )}
    </>
  );
}

/** The confirmations to tick, each in its own row, with its error under it. */
export function Consents(props: {
  consents: readonly AgreementConsent[];
  ticked: ReadonlySet<string>;
  errors: Errors;
  onToggle: (key: string) => void;
  termsPath: string;
  termsName: string;
}) {
  const { consents, ticked, errors, onToggle, termsPath, termsName } = props;
  return (
    <div className={styles.confirms}>
      {consents.map((consent) => {
        const errorKey = consentErrorKey(consent.key);
        const error = errors[errorKey];
        const id = fieldId(errorKey);
        return (
          <React.Fragment key={consent.key}>
            <Check
              id={id}
              checked={ticked.has(consent.key)}
              onChange={() => onToggle(consent.key)}
              invalid={Boolean(error)}
              describedBy={error ? `${id}-error` : undefined}
            >
              <ConsentText text={consent.text} termsPath={termsPath} termsName={termsName} />
            </Check>
            {error && (
              <p className={styles.error} id={`${id}-error`} role="alert">
                {errorText(error)}
              </p>
            )}
          </React.Fragment>
        );
      })}
    </div>
  );
}

/** A removal request starts with what it does, and the way back to the update. */
export function RemovalNotice({ title, intro, back, onBack }: { title: string; intro: string; back: string; onBack: () => void }) {
  return (
    <Section id="removal" title={title} hint={intro}>
      <button type="button" className={`${styles.link_button} ${styles.back}`} onClick={onBack}>
        ‹ {back}
      </button>
    </Section>
  );
}

/** The end of the form: what went wrong when sending, the button, then what happens next. */
export function SaveBlock(props: { sending: boolean; label: string; banner: Banner | null; children?: ReactNode }) {
  const { sending, label, banner, children } = props;
  return (
    <div className={styles.save}>
      {banner && (
        <p className={styles.banner} role="alert">
          {fill(COPY.banners[banner], { email: COPY.contactEmail })}
        </p>
      )}
      <button type="submit" className={`${styles.btn} ${styles.btn_primary} ${styles.btn_big}`} disabled={sending}>
        {sending && <span className={styles.spinner} aria-hidden="true" />}
        {sending ? COPY.submit.sending : label}
      </button>
      {children}
    </div>
  );
}

/** Under the save button while updating: asking to be removed is possible, but not the page's purpose. */
export function RemovalAsk({ ask, link, onAsk }: { ask: string; link: string; onAsk: () => void }) {
  return (
    <p>
      {ask}{" "}
      <button type="button" className={styles.link_button} onClick={onAsk}>
        {link}
      </button>
    </p>
  );
}
