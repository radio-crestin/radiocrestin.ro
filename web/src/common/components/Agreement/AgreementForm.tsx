import React, { useEffect, useRef, useState } from "react";
import ContactPage from "@/components/Contact/ContactPage";
import Field, { inputId } from "@/components/Contact/Field";
import { fill, type FieldCopy } from "@/components/Contact/copyText";
import { CheckIcon, MusicIcon, RadioIcon } from "@/components/Contact/icons";
import { isRequired, withScheme, type Errors, type FieldDef, type FieldError, type Values } from "@/components/Contact/schema";
import contactStyles from "@/components/Contact/styles.module.scss";
import {
  agreementArtworkUrl,
  answerAgreement,
  loadAgreement,
  type AgreementPage,
  type ArtworkAnswer,
} from "@/services/agreement";
import ArtworkField, { type ArtworkChoice } from "./ArtworkField";
import StreamField from "./StreamField";
import WhatsAppField from "./WhatsAppField";
import { AGREEMENT_COPY as COPY, KIND_COPY, PRIVACY_PATH, fieldCopyFor } from "./copy";
import {
  NOTES_FIELD,
  accepting,
  allFields,
  codeFromLocation,
  consentErrorKey,
  isShown,
  newSessionId,
  sectionsFor,
  STREAM_FIELD,
  touchedErrors,
  validateAgreement,
  WHATSAPP_FIELD,
  WHATSAPP_SAME,
  whatsappIsPhone,
  type Decision,
  type Kind,
  type OwnerType,
} from "./fields";
import styles from "./styles.module.scss";

type View =
  | { kind: "loading" }
  | { kind: "not_found" }
  | { kind: "load_error"; message: string }
  | { kind: "form" }
  | { kind: "sent"; decision: Decision; email: string };

type Banner = keyof typeof COPY.banners;

const NO_STATIONS: never[] = [];
const NONE_TICKED: ReadonlySet<string> = new Set();

const KEEP_CURRENT: ArtworkChoice = { kind: "current" };

// Our own logo stands in for a station without artwork: it is not the station's.
const isOwnArtwork = (url: string) => Boolean(url) && !url.includes("/images/radiocrestin_logo");

const formatDate = (iso: string) =>
  new Date(iso).toLocaleDateString("ro-RO", { day: "numeric", month: "long", year: "numeric" });

function errorText(error: FieldError): string {
  return fill(COPY.errors[error.code] ?? COPY.errors.required, error.params);
}

function fieldCopy(kind: Kind, name: string, values: Values): FieldCopy {
  const byOwner = COPY.ownerFields[name];
  if (byOwner) return { label: byOwner[(values.owner_type as OwnerType) || "company"] ?? byOwner.company };
  return fieldCopyFor(kind, name);
}

/** The API's {field: code} errors as the form shows them. */
function fromServerErrors(kind: Kind, serverErrors: Record<string, string>): Errors {
  const limits = new Map(allFields(kind).map((field) => [field.name, field.maxLength]));
  const errors: Errors = {};
  for (const [name, code] of Object.entries(serverErrors)) {
    if (name === "consents") continue;
    if (name.startsWith("consent_")) errors[name] = { code: "consent_required" };
    else if (code === "too_long" && limits.get(name)) errors[name] = { code, params: { max: limits.get(name)! } };
    else errors[name] = { code };
  }
  return errors;
}

/** The form's order: the sections (the logo right after the name), the notes, then the confirmations. */
function focusFirst(kind: Kind, errors: Errors, consentKeys: readonly string[]) {
  const fields = allFields(kind).flatMap((f) => (f.name === "name" ? ["name", "artwork"] : [f.name]));
  const order = [...fields, ...consentKeys.map(consentErrorKey)];
  const name = order.find((n) => errors[n]);
  if (!name) return;
  const element = document.getElementById(inputId(name));
  element?.scrollIntoView({ behavior: "smooth", block: "center" });
  element?.focus({ preventScroll: true });
}

/** What the answer sends about the logo: only when it keeps the details. */
function artworkAnswer(choice: ArtworkChoice): ArtworkAnswer {
  if (choice.kind === "new") return { logo: choice.logo };
  return choice.kind === "pending" ? { keep: true } : null;
}

/** What the API receives: the decision and the fields shown for it, trimmed; links get https://. */
function answerFields(kind: Kind, values: Values): Record<string, string> {
  const fields: Record<string, string> = { decision: values.decision || "accept" };
  for (const field of allFields(kind)) {
    if (!isShown(kind, field, values)) continue;
    const value = (values[field.name] ?? "").trim();
    fields[field.name] = field.type === "url" && value ? withScheme(value) : value;
  }
  if (WHATSAPP_FIELD.name in fields && whatsappIsPhone(values)) fields.whatsapp = fields.phone ?? "";
  return fields;
}

export default function AgreementForm() {
  const [code, setCode] = useState<string | null>(null);
  const [page, setPage] = useState<AgreementPage | null>(null);
  const [view, setView] = useState<View>({ kind: "loading" });
  const [values, setValues] = useState<Values>({});
  const [ticked, setTicked] = useState<ReadonlySet<string>>(NONE_TICKED);
  const [errors, setErrors] = useState<Errors>({});
  const [submitted, setSubmitted] = useState(false);
  const [touched, setTouched] = useState<ReadonlySet<string>>(NONE_TICKED);
  const [sending, setSending] = useState(false);
  const [banner, setBanner] = useState<Banner | null>(null);
  const [artworkChoice, setArtworkChoice] = useState<ArtworkChoice>(KEEP_CURRENT);
  // One id for this open page, kept with every answer sent from it (the answer's browser session).
  const [sessionId] = useState(newSessionId);
  const topRef = useRef<HTMLDivElement>(null);

  const kind: Kind = page?.kind === "producer" ? "producer" : "station";
  const own = KIND_COPY[kind];
  const consentKeys = page?.consents.map((c) => c.key) ?? [];

  function start(loaded: AgreementPage) {
    setPage(loaded);
    // A returning party starts from its last answer, but ticks the confirmations again.
    const { phone, whatsapp } = loaded.values;
    setValues({
      ...loaded.values,
      decision: loaded.answer?.decision ?? "accept",
      [WHATSAPP_SAME]: whatsapp && whatsapp === phone ? "1" : "",
    });
    setTicked(NONE_TICKED);
    setArtworkChoice(loaded.artwork?.pending ? { kind: "pending" } : KEEP_CURRENT);
    setErrors({});
    setTouched(NONE_TICKED);
    setSubmitted(false);
    setBanner(null);
    setView({ kind: "form" });
  }

  async function load(currentCode: string) {
    setView({ kind: "loading" });
    const result = await loadAgreement(currentCode);
    if (result.status === "ok") start(result.page);
    else if (result.status === "not_found") setView({ kind: "not_found" });
    else setView({ kind: "load_error", message: fill(COPY.banners[result.status], { email: COPY.contactEmail }) });
  }

  // Once, on the client: the code is in the URL.
  useEffect(() => {
    const found = codeFromLocation(window.location.pathname, window.location.search);
    setCode(found);
    if (found) load(found);
    else setView({ kind: "not_found" });
  }, []);

  function update(nextValues: Values, nextTicked: ReadonlySet<string>) {
    setValues(nextValues);
    setTicked(nextTicked);
    // After the first attempt, errors follow the answers as they change.
    if (submitted) setErrors(validateAgreement(kind, nextValues, nextTicked, consentKeys));
  }

  const setValue = (name: string, value: string) => update({ ...values, [name]: value }, ticked);

  /** A field the user leaves shows its error from then on, as it changes (before the first save). */
  function markTouched(event: React.FocusEvent<HTMLFormElement>) {
    const target = event.target as EventTarget;
    const name = target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement ? target.name : "";
    if (name && !touched.has(name)) setTouched(new Set(touched).add(name));
  }

  function changeArtwork(choice: ArtworkChoice) {
    setArtworkChoice(choice);
    if (errors.artwork) {
      const { artwork: _fixed, ...rest } = errors;
      setErrors(rest);
    }
  }

  // The tab shows the party's name, as the page's title does.
  useEffect(() => {
    if (page) document.title = `${fill(KIND_COPY[kind].title, { name: page.subject.title })} | Radio Creștin`;
  }, [page, kind]);

  function setDecision(decision: Decision) {
    setValue("decision", decision);
    setBanner(null);
    topRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function toggle(key: string) {
    const next = new Set(ticked);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    update(values, next);
  }

  async function onSubmit(event: React.SyntheticEvent) {
    event.preventDefault();
    if (!code || !page) return;
    setSubmitted(true);
    const found = validateAgreement(kind, values, ticked, consentKeys);
    setErrors(found);
    if (Object.keys(found).length) {
      const onlyConsents = Object.keys(found).every((name) => name.startsWith("consent_"));
      setBanner(onlyConsents ? "consents" : "invalid");
      focusFirst(kind, found, consentKeys);
      return;
    }

    setSending(true);
    setBanner(null);
    const fields = answerFields(kind, values);
    const consents = accepting(values) ? consentKeys.filter((key) => ticked.has(key)) : [];
    const artwork = accepting(values) ? artworkAnswer(artworkChoice) : null;
    const result = await answerAgreement(code, fields, consents, sessionId, artwork);
    setSending(false);
    if (result.status === "ok") {
      setPage(result.page);
      setView({ kind: "sent", decision: fields.decision as Decision, email: fields.representative_email });
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    if (result.status === "invalid") {
      const serverErrors = fromServerErrors(kind, result.errors);
      setErrors(serverErrors);
      setBanner("invalid");
      focusFirst(kind, serverErrors, consentKeys);
      return;
    }
    setBanner(result.status);
    topRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  if (view.kind === "loading") {
    return (
      <ContactPage
        analytics={false}
        hero={
          <p className={styles.loading} role="status">
            <span className={contactStyles.spinner} aria-hidden="true" /> {COPY.loading}
          </p>
        }
      />
    );
  }

  if (view.kind === "not_found" || view.kind === "load_error") {
    const isMissing = view.kind === "not_found";
    return (
      <ContactPage
        analytics={false}
        hero={
          <>
            <h1 className={contactStyles.hero_title}>{isMissing ? COPY.notFound.title : COPY.loadError.title}</h1>
            <p className={contactStyles.hero_intro}>
              {isMissing ? fill(COPY.notFound.body, { email: COPY.contactEmail }) : view.message}
            </p>
            {!isMissing && code && (
              <button type="button" className={contactStyles.secondary_button} onClick={() => load(code)}>
                {COPY.loadError.retry}
              </button>
            )}
          </>
        }
      />
    );
  }

  const name = page!.subject.title;
  const thumbnail = page!.subject.thumbnail_url;

  if (view.kind === "sent") {
    const body = view.decision === "accept" ? COPY.success.accept : own.successDecline;
    return (
      <ContactPage
        analytics={false}
        hero={
          <div className={contactStyles.success} role="status">
            <span className={contactStyles.success_icon}>
              <CheckIcon />
            </span>
            <h1 className={contactStyles.hero_title}>{COPY.success.title}</h1>
            <p className={contactStyles.hero_intro}>{fill(body, { name, email: view.email })}</p>
            <div className={contactStyles.success_actions}>
              <button type="button" className={contactStyles.secondary_button} onClick={() => start(page!)}>
                {COPY.success.change}
              </button>
              <a href="/" className={contactStyles.submit}>
                {COPY.success.home}
              </a>
            </div>
          </div>
        }
      />
    );
  }

  const isAccepting = accepting(values);
  const sections = sectionsFor(kind);
  const shownSections = sections.filter((section) => !section.showIf || section.showIf(values));
  const stepTitles: string[] = [...shownSections.map((s) => s.title), ...(isAccepting ? ["confirm"] : [])];
  const step = (title: string) => stepTitles.indexOf(title) + 1;
  const sectionCopy = {
    subject: own.subject,
    owner: { ...COPY.sections.owner, hint: own.ownerHint },
    representative: { ...COPY.sections.representative, hint: own.representativeHint },
    decline: COPY.sections.decline,
    confirm: { ...COPY.sections.confirm, hint: fill(COPY.sections.confirm.hint, { terms: own.termsName }) },
  };

  // After the first save every error shows; before it, those of the fields the user has left, live.
  const shownErrors = submitted ? errors : touchedErrors(validateAgreement(kind, values, ticked, consentKeys), touched);

  function renderField(field: FieldDef) {
    if (!isShown(kind, field, values)) return null;
    let error = shownErrors[field.name];
    if (field === STREAM_FIELD && error?.code === "invalid_url") error = { code: "invalid_stream_url" };
    const props = {
      field,
      copy: fieldCopy(kind, field.name, values),
      value: values[field.name] ?? "",
      error: error ? errorText(error) : undefined,
      required: isRequired(field, values),
      onChange: (value: string) => setValue(field.name, value),
    };
    if (field === STREAM_FIELD) return <StreamField key={field.name} {...props} />;
    if (field === WHATSAPP_FIELD) {
      return (
        <WhatsAppField
          key={field.name}
          {...props}
          phone={values.phone ?? ""}
          sameAsPhone={whatsappIsPhone(values)}
          onSameAsPhoneChange={(same) => setValue(WHATSAPP_SAME, same ? "1" : "")}
        />
      );
    }
    return <Field key={field.name} {...props} stations={NO_STATIONS} />;
  }

  function sectionHead(title: keyof typeof sectionCopy) {
    const { title: heading, hint } = sectionCopy[title];
    return (
      <div className={contactStyles.section_head}>
        <span className={contactStyles.step} aria-hidden="true">
          {step(title)}
        </span>
        <div>
          <h2 className={contactStyles.section_title} id={`agreement-section-${title}`}>
            {heading}
          </h2>
          {hint && <p className={contactStyles.section_hint}>{hint}</p>}
        </div>
      </div>
    );
  }

  return (
    <ContactPage
      analytics={false}
      hero={
        <>
          <p className={contactStyles.eyebrow}>{own.eyebrow}</p>
          <span className={contactStyles.header_icon} aria-hidden="true">
            {kind === "producer" ? <MusicIcon /> : <RadioIcon />}
          </span>
          <h1 className={contactStyles.hero_title}>{fill(own.title, { name })}</h1>
          <p className={contactStyles.hero_intro}>{fill(own.intro, { name })}</p>
          {page!.answer && (
            <p className={styles.answered}>
              {fill(page!.answer.decision === "accept" ? COPY.answeredAccept : own.declined, {
                date: formatDate(page!.answer.at),
              })}
            </p>
          )}
        </>
      }
    >
      <div ref={topRef} />
      {banner && (
        <div className={contactStyles.banner} role="alert">
          {fill(COPY.banners[banner], { email: COPY.contactEmail })}
        </div>
      )}

      <form className={contactStyles.form} onSubmit={onSubmit} onBlur={markTouched} noValidate>
        {!isAccepting && (
          <section className={`${contactStyles.section} ${styles.removal}`} aria-labelledby="agreement-removal">
            <h2 className={contactStyles.section_title} id="agreement-removal">
              {own.removal.title}
            </h2>
            <p className={contactStyles.section_hint}>{own.removal.intro}</p>
            <button type="button" className={styles.link_button} onClick={() => setDecision("accept")}>
              ‹ {own.removal.back}
            </button>
          </section>
        )}

        {shownSections.map((section) => (
          <section key={section.title} className={contactStyles.section} aria-labelledby={`agreement-section-${section.title}`}>
            {sectionHead(section.title)}
            <div className={contactStyles.fields}>
              {section.fields.map((field) => (
                <React.Fragment key={field.name}>
                  {renderField(field)}
                  {/* The logo sits right under the name: changing it is part of the details. */}
                  {field.name === "name" && section.title === "subject" && isAccepting && (
                    <ArtworkField
                      id={inputId("artwork")}
                      kind={kind}
                      name={name}
                      currentUrl={isOwnArtwork(thumbnail) ? thumbnail : ""}
                      editableUrl={(which) => agreementArtworkUrl(code!, which)}
                      choice={artworkChoice}
                      onChange={changeArtwork}
                      error={shownErrors.artwork ? errorText(shownErrors.artwork) : undefined}
                    />
                  )}
                </React.Fragment>
              ))}
            </div>
          </section>
        ))}

        {isAccepting && (
          <section className={contactStyles.section} aria-labelledby="agreement-section-confirm">
            {sectionHead("confirm")}
            <div className={contactStyles.fields}>{renderField(NOTES_FIELD)}</div>
            <div className={`${styles.consents} ${styles.after_notes}`}>
              {page!.consents.map((consent) => {
                const errorKey = consentErrorKey(consent.key);
                const error = shownErrors[errorKey];
                return (
                  <div key={consent.key} className={contactStyles.field} data-invalid={error ? "" : undefined}>
                    <label className={`${contactStyles.choice} ${styles.consent}`}>
                      <input
                        type="checkbox"
                        id={inputId(errorKey)}
                        checked={ticked.has(consent.key)}
                        aria-invalid={error ? true : undefined}
                        aria-describedby={error ? `${inputId(errorKey)}-error` : undefined}
                        onChange={() => toggle(consent.key)}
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
            <p className={styles.terms_links}>
              <a href={own.termsPath} target="_blank" rel="noopener">
                {own.termsName}
              </a>
              {" · "}
              <a href={PRIVACY_PATH} target="_blank" rel="noopener">
                {COPY.privacy.policy}
              </a>
            </p>
          </section>
        )}

        <button type="submit" className={contactStyles.submit} disabled={sending}>
          {sending && <span className={contactStyles.spinner} aria-hidden="true" />}
          {sending ? COPY.submit.sending : isAccepting ? COPY.submit.accept : own.submitDecline}
        </button>
        {isAccepting && <p className={contactStyles.privacy}>{COPY.afterSubmit}</p>}
        {!isAccepting && (
          <p className={styles.terms_links}>
            <a href={own.termsPath} target="_blank" rel="noopener">
              {own.termsName}
            </a>
            {" · "}
            <a href={PRIVACY_PATH} target="_blank" rel="noopener">
              {COPY.privacy.policy}
            </a>
          </p>
        )}
        {isAccepting && (
          <p className={`${contactStyles.privacy} ${styles.removal_ask}`}>
            {fill(own.removal.ask, { name })}{" "}
            <button type="button" className={styles.link_button} onClick={() => setDecision("decline")}>
              {own.removal.askLink}
            </button>
          </p>
        )}
      </form>
    </ContactPage>
  );
}
