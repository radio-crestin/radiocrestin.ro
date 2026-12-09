import React, { useEffect, useRef, useState } from "react";
import ContactPage from "@/components/Contact/ContactPage";
import Field, { inputId } from "@/components/Contact/Field";
import { fill, type FieldCopy } from "@/components/Contact/copyText";
import { CheckIcon } from "@/components/Contact/icons";
import { isRequired, withScheme, type Errors, type FieldDef, type FieldError, type Values } from "@/components/Contact/schema";
import contactStyles from "@/components/Contact/styles.module.scss";
import { answerAgreement, loadAgreement, type AgreementPage } from "@/services/stationAgreement";
import { AGREEMENT_COPY as COPY, AGREEMENT_PATHS } from "./copy";
import {
  ALL_FIELDS,
  NOTES_FIELD,
  SECTIONS,
  SIGNATURE_FIELD,
  accepting,
  codeFromLocation,
  consentErrorKey,
  isShown,
  validateAgreement,
  type Choices,
  type Decision,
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
const NO_CHOICES: Choices = { platforms: new Set(), consents: new Set() };

const formatDate = (iso: string) =>
  new Date(iso).toLocaleDateString("ro-RO", { day: "numeric", month: "long", year: "numeric" });

function errorText(error: FieldError): string {
  return fill(COPY.errors[error.code] ?? COPY.errors.required, error.params);
}

function fieldCopy(name: string, values: Values): FieldCopy {
  const byOwner = COPY.ownerFields[name];
  if (byOwner) return { label: byOwner[(values.owner_type as OwnerType) || "company"] ?? byOwner.company };
  const copy = COPY.fields[name] ?? { label: name };
  if (name === SIGNATURE_FIELD.name) {
    return { ...copy, hint: values.representative_name?.trim() ? fill(copy.hint ?? "", { name: values.representative_name.trim() }) : undefined };
  }
  return copy;
}

/** The API's {field: code} errors as the form shows them. */
function fromServerErrors(serverErrors: Record<string, string>): Errors {
  const limits = new Map(ALL_FIELDS.map((field) => [field.name, field.maxLength]));
  const errors: Errors = {};
  for (const [name, code] of Object.entries(serverErrors)) {
    if (name === "consents") continue;
    if (name.startsWith("consent_")) errors[name] = { code: "consent_required" };
    else if (name === "platforms") errors[name] = { code: "platforms_required" };
    else if (code === "too_long" && limits.get(name)) errors[name] = { code, params: { max: limits.get(name)! } };
    else errors[name] = { code };
  }
  return errors;
}

/** The form's order: the sections, the platforms and notes, then the confirmations and the signature. */
function focusFirst(errors: Errors, consentKeys: readonly string[]) {
  const order = [
    ...SECTIONS.flatMap((section) => section.fields.map((f) => f.name)),
    "platforms",
    NOTES_FIELD.name,
    ...consentKeys.map(consentErrorKey),
    SIGNATURE_FIELD.name,
  ];
  const name = order.find((n) => errors[n]);
  if (!name) return;
  const element = document.getElementById(inputId(name));
  element?.scrollIntoView({ behavior: "smooth", block: "center" });
  element?.focus({ preventScroll: true });
}

/** What the API receives: the decision and the fields shown for it, trimmed; links get https://. */
function answerFields(values: Values): Record<string, string> {
  const fields: Record<string, string> = { decision: values.decision || "accept" };
  for (const field of ALL_FIELDS) {
    if (!isShown(field, values)) continue;
    const value = (values[field.name] ?? "").trim();
    fields[field.name] = field.type === "url" && value ? withScheme(value) : value;
  }
  return fields;
}

export default function StationAgreementForm() {
  const [code, setCode] = useState<string | null>(null);
  const [page, setPage] = useState<AgreementPage | null>(null);
  const [view, setView] = useState<View>({ kind: "loading" });
  const [values, setValues] = useState<Values>({});
  const [choices, setChoices] = useState<Choices>(NO_CHOICES);
  const [errors, setErrors] = useState<Errors>({});
  const [submitted, setSubmitted] = useState(false);
  const [sending, setSending] = useState(false);
  const [banner, setBanner] = useState<Banner | null>(null);
  const topRef = useRef<HTMLDivElement>(null);

  const consentKeys = page?.consents.map((c) => c.key) ?? [];

  function start(loaded: AgreementPage) {
    setPage(loaded);
    // A returning station starts from its last answer, but ticks and signs again.
    setValues({ ...loaded.values, decision: loaded.answer?.decision ?? "accept", signature: "" });
    setChoices({ platforms: new Set(loaded.platforms.selected), consents: new Set() });
    setErrors({});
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

  function update(nextValues: Values, nextChoices: Choices) {
    setValues(nextValues);
    setChoices(nextChoices);
    // After the first attempt, errors follow the answers as they change.
    if (submitted) setErrors(validateAgreement(nextValues, nextChoices, consentKeys));
  }

  const setValue = (name: string, value: string) => update({ ...values, [name]: value }, choices);

  function setDecision(decision: Decision) {
    setValue("decision", decision);
    setBanner(null);
    topRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function toggle(kind: keyof Choices, key: string) {
    const next = new Set(choices[kind]);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    update(values, { ...choices, [kind]: next });
  }

  async function onSubmit(event: React.SyntheticEvent) {
    event.preventDefault();
    if (!code || !page) return;
    setSubmitted(true);
    const found = validateAgreement(values, choices, consentKeys);
    setErrors(found);
    if (Object.keys(found).length) {
      const onlyConsents = Object.keys(found).every((name) => name.startsWith("consent_"));
      setBanner(onlyConsents ? "consents" : "invalid");
      focusFirst(found, consentKeys);
      return;
    }

    setSending(true);
    setBanner(null);
    const fields = answerFields(values);
    const sent = accepting(values)
      ? { platforms: page.platforms.options.filter((key) => choices.platforms.has(key)), consents: [...choices.consents] }
      : { platforms: [], consents: [] };
    const result = await answerAgreement(code, fields, sent);
    setSending(false);
    if (result.status === "ok") {
      setPage(result.page);
      setView({ kind: "sent", decision: fields.decision as Decision, email: fields.representative_email });
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    if (result.status === "invalid") {
      const serverErrors = fromServerErrors(result.errors);
      setErrors(serverErrors);
      setBanner("invalid");
      focusFirst(serverErrors, consentKeys);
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
            <p className={contactStyles.eyebrow}>{COPY.eyebrow}</p>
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

  const station = page!.station.title;

  if (view.kind === "sent") {
    const body = view.decision === "accept" ? COPY.success.accept : COPY.success.decline;
    return (
      <ContactPage
        analytics={false}
        hero={
          <div className={contactStyles.success} role="status">
            <span className={contactStyles.success_icon}>
              <CheckIcon />
            </span>
            <h1 className={contactStyles.hero_title}>{COPY.success.title}</h1>
            <p className={contactStyles.hero_intro}>{fill(body, { station, email: view.email })}</p>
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
  const shownSections = SECTIONS.filter((section) => !section.showIf || section.showIf(values));
  const stepTitles = [
    ...shownSections.map((s) => s.title),
    ...(isAccepting ? (["platforms", "confirm"] as const) : []),
  ];
  const step = (title: string) => stepTitles.indexOf(title as (typeof stepTitles)[number]) + 1;

  function renderField(field: FieldDef) {
    if (!isShown(field, values)) return null;
    return (
      <Field
        key={field.name}
        field={field}
        copy={fieldCopy(field.name, values)}
        value={values[field.name] ?? ""}
        error={errors[field.name] ? errorText(errors[field.name]) : undefined}
        required={isRequired(field, values)}
        stations={NO_STATIONS}
        onChange={(value) => setValue(field.name, value)}
      />
    );
  }

  function sectionHead(title: keyof typeof COPY.sections, hint?: string) {
    return (
      <div className={contactStyles.section_head}>
        <span className={contactStyles.step} aria-hidden="true">
          {step(title)}
        </span>
        <div>
          <h2 className={contactStyles.section_title} id={`agreement-section-${title}`}>
            {COPY.sections[title].title}
          </h2>
          {(hint ?? COPY.sections[title].hint) && (
            <p className={contactStyles.section_hint}>{hint ?? COPY.sections[title].hint}</p>
          )}
        </div>
      </div>
    );
  }

  return (
    <ContactPage
        analytics={false}
      hero={
        <>
          <div className={styles.station}>
            {page!.station.thumbnail_url && (
              <img className={styles.station_logo} src={page!.station.thumbnail_url} alt="" width={64} height={64} />
            )}
            <p className={contactStyles.eyebrow}>{COPY.eyebrow}</p>
          </div>
          <h1 className={contactStyles.hero_title}>{fill(COPY.title, { station })}</h1>
          <p className={contactStyles.hero_intro}>{fill(COPY.intro, { station })}</p>
          {page!.answer && (
            <p className={styles.answered}>
              {fill(COPY.answered[page!.answer.decision], { date: formatDate(page!.answer.at) })}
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

      <form className={contactStyles.form} onSubmit={onSubmit} noValidate>
        {!isAccepting && (
          <section className={`${contactStyles.section} ${styles.removal}`} aria-labelledby="agreement-removal">
            <h2 className={contactStyles.section_title} id="agreement-removal">
              {COPY.removal.title}
            </h2>
            <p className={contactStyles.section_hint}>{COPY.removal.intro}</p>
            <button type="button" className={styles.link_button} onClick={() => setDecision("accept")}>
              ‹ {COPY.removal.back}
            </button>
          </section>
        )}

        {shownSections.map((section) => (
          <section key={section.title} className={contactStyles.section} aria-labelledby={`agreement-section-${section.title}`}>
            {sectionHead(section.title)}
            <div className={contactStyles.fields}>{section.fields.map(renderField)}</div>
          </section>
        ))}

        {isAccepting && (
          <section className={contactStyles.section} aria-labelledby="agreement-section-platforms">
            {sectionHead("platforms")}
            <div className={contactStyles.field} data-invalid={errors.platforms ? "" : undefined}>
              <div className={styles.platforms} role="group" aria-labelledby="agreement-section-platforms">
                {page!.platforms.options.map((key, index) => (
                  <label key={key} className={contactStyles.choice}>
                    <input
                      type="checkbox"
                      id={index === 0 ? inputId("platforms") : undefined}
                      checked={choices.platforms.has(key)}
                      onChange={() => toggle("platforms", key)}
                    />
                    <span className={contactStyles.choice_text}>{COPY.platformLabels[key] ?? key}</span>
                  </label>
                ))}
              </div>
              {errors.platforms && (
                <p className={contactStyles.error} role="alert">
                  {errorText(errors.platforms)}
                </p>
              )}
            </div>
            <div className={`${contactStyles.fields} ${styles.after_platforms}`}>{renderField(NOTES_FIELD)}</div>
          </section>
        )}

        {isAccepting && (
          <section className={contactStyles.section} aria-labelledby="agreement-section-confirm">
            {sectionHead("confirm", fill(COPY.sections.confirm.hint, { version: page!.terms.version }))}
            <div className={styles.consents}>
              {page!.consents.map((consent) => {
                const name = consentErrorKey(consent.key);
                const error = errors[name];
                return (
                  <div key={consent.key} className={contactStyles.field} data-invalid={error ? "" : undefined}>
                    <label className={`${contactStyles.choice} ${styles.consent}`}>
                      <input
                        type="checkbox"
                        id={inputId(name)}
                        checked={choices.consents.has(consent.key)}
                        aria-invalid={error ? true : undefined}
                        aria-describedby={error ? `${inputId(name)}-error` : undefined}
                        onChange={() => toggle("consents", consent.key)}
                      />
                      <span className={contactStyles.choice_text}>{consent.text}</span>
                    </label>
                    {error && (
                      <p className={contactStyles.error} id={`${inputId(name)}-error`} role="alert">
                        {errorText(error)}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
            <p className={styles.terms_links}>
              <a href={AGREEMENT_PATHS.terms} target="_blank" rel="noopener">
                {COPY.privacy.terms}
              </a>
              {" · "}
              <a href={AGREEMENT_PATHS.privacy} target="_blank" rel="noopener">
                {COPY.privacy.policy}
              </a>
            </p>
            <div className={`${contactStyles.fields} ${styles.after_platforms}`}>{renderField(SIGNATURE_FIELD)}</div>
          </section>
        )}

        <button type="submit" className={contactStyles.submit} disabled={sending}>
          {sending && <span className={contactStyles.spinner} aria-hidden="true" />}
          {sending ? COPY.submit.sending : isAccepting ? COPY.submit.accept : COPY.submit.decline}
        </button>
        {isAccepting && <p className={contactStyles.privacy}>{COPY.afterSubmit}</p>}
        <p className={contactStyles.privacy}>
          {COPY.privacy.before}
          <a href={AGREEMENT_PATHS.terms}>{COPY.privacy.terms}</a>
          {COPY.privacy.and}
          <a href={AGREEMENT_PATHS.privacy}>{COPY.privacy.policy}</a>
          {COPY.privacy.after}
        </p>
        {isAccepting && (
          <p className={`${contactStyles.privacy} ${styles.removal_ask}`}>
            {fill(COPY.removal.ask, { station })}{" "}
            <button type="button" className={styles.link_button} onClick={() => setDecision("decline")}>
              {COPY.removal.askLink}
            </button>
          </p>
        )}
      </form>
    </ContactPage>
  );
}
