// The form of one party: a music producer, or a station when the API is older than the owner's page
// (it sends no `stations`). Its fields are the API's own names (fields.ts).
import React, { useRef, useState } from "react";
import Field, { inputId } from "@/components/Contact/Field";
import { fill, type FieldCopy } from "@/components/Contact/copyText";
import { isRequired, withScheme, type Errors, type FieldDef, type Values } from "@/components/Contact/schema";
import contactStyles from "@/components/Contact/styles.module.scss";
import { agreementArtworkUrl, answerAgreement, type AgreementPage, type AnswerFile } from "@/services/agreement";
import ArtworkField, { type ArtworkChoice } from "./ArtworkField";
import StreamField from "./StreamField";
import WhatsAppField from "./WhatsAppField";
import { AGREEMENT_COPY as COPY, KIND_COPY, fieldCopyFor } from "./copy";
import {
  NOTES_FIELD,
  accepting,
  allFields,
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
import {
  BannerAlert,
  Consents,
  errorText,
  focusField,
  isOwnArtwork,
  leftField,
  NONE,
  RemovalAsk,
  RemovalNotice,
  SectionHead,
  SubmitButton,
  TermsLinks,
  type Banner,
} from "./parts";

export interface FormProps {
  code: string;
  page: AgreementPage;
  /** The answer was saved: the API's page after it, and where its copy went. */
  onSent: (page: AgreementPage, decision: Decision, email: string) => void;
}

const NO_STATIONS: never[] = [];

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
  const name = [...fields, ...consentKeys.map(consentErrorKey)].find((n) => errors[n]);
  if (name) focusField(name);
}

/** What the answer sends about the logo: only when it keeps the details. */
function artworkAnswer(choice: ArtworkChoice): { fields: Record<string, string>; files: AnswerFile[] } {
  if (choice.kind === "new") return { fields: {}, files: [{ name: "artwork", file: choice.logo, filename: "sigla.png" }] };
  return { fields: choice.kind === "pending" ? { artwork_keep: "1" } : {}, files: [] };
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

/** A returning party starts from its last answer, but ticks the confirmations again. */
function initialValues(page: AgreementPage): Values {
  const { phone, whatsapp } = page.values;
  return {
    ...page.values,
    decision: page.answer?.decision ?? "accept",
    [WHATSAPP_SAME]: whatsapp && whatsapp === phone ? "1" : "",
  };
}

export default function SingleForm({ code, page, onSent }: FormProps) {
  const [values, setValues] = useState<Values>(() => initialValues(page));
  const [ticked, setTicked] = useState<ReadonlySet<string>>(NONE);
  const [errors, setErrors] = useState<Errors>({});
  const [submitted, setSubmitted] = useState(false);
  const [touched, setTouched] = useState<ReadonlySet<string>>(NONE);
  const [sending, setSending] = useState(false);
  const [banner, setBanner] = useState<Banner | null>(null);
  const [artworkChoice, setArtworkChoice] = useState<ArtworkChoice>(() =>
    page.artwork?.pending ? { kind: "pending" } : { kind: "current" },
  );
  // One id for this open page, kept with every answer sent from it (the answer's browser session).
  const [sessionId] = useState(newSessionId);
  const topRef = useRef<HTMLDivElement>(null);

  const kind: Kind = page.kind === "producer" ? "producer" : "station";
  const own = KIND_COPY[kind];
  const consentKeys = page.consents.map((c) => c.key);
  const name = page.subject.title;
  const thumbnail = page.subject.thumbnail_url;

  function update(nextValues: Values, nextTicked: ReadonlySet<string>) {
    setValues(nextValues);
    setTicked(nextTicked);
    // After the first attempt, errors follow the answers as they change.
    if (submitted) setErrors(validateAgreement(kind, nextValues, nextTicked, consentKeys));
  }

  const setValue = (field: string, value: string) => update({ ...values, [field]: value }, ticked);

  /** A field the user leaves shows its error from then on, as it changes (before the first save). */
  function markTouched(event: React.FocusEvent<HTMLFormElement>) {
    const left = leftField(event);
    if (left && !touched.has(left)) setTouched(new Set(touched).add(left));
  }

  function changeArtwork(choice: ArtworkChoice) {
    setArtworkChoice(choice);
    if (errors.artwork) {
      const { artwork: _fixed, ...rest } = errors;
      setErrors(rest);
    }
  }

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
    setSubmitted(true);
    const found = validateAgreement(kind, values, ticked, consentKeys);
    setErrors(found);
    if (Object.keys(found).length) {
      const onlyConsents = Object.keys(found).every((field) => field.startsWith("consent_"));
      setBanner(onlyConsents ? "consents" : "invalid");
      focusFirst(kind, found, consentKeys);
      return;
    }

    setSending(true);
    setBanner(null);
    const fields = answerFields(kind, values);
    const consents = accepting(values) ? consentKeys.filter((key) => ticked.has(key)) : [];
    const artwork = accepting(values) ? artworkAnswer(artworkChoice) : { fields: {}, files: [] };
    const result = await answerAgreement(code, { ...fields, ...artwork.fields }, consents, sessionId, artwork.files);
    setSending(false);
    if (result.status === "ok") {
      onSent(result.page, fields.decision as Decision, fields.representative_email);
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

  const isAccepting = accepting(values);
  const shownSections = sectionsFor(kind).filter((section) => !section.showIf || section.showIf(values));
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

  const sectionHead = (title: keyof typeof sectionCopy) => (
    <SectionHead step={step(title)} id={`agreement-section-${title}`} {...sectionCopy[title]} />
  );

  return (
    <>
      <div ref={topRef} />
      <BannerAlert banner={banner} />

      <form className={contactStyles.form} onSubmit={onSubmit} onBlur={markTouched} noValidate>
        {!isAccepting && (
          <RemovalNotice title={own.removal.title} intro={own.removal.intro} back={own.removal.back} onBack={() => setDecision("accept")} />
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
                      editableUrl={(which) => agreementArtworkUrl(code, which)}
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
            <Consents consents={page.consents} ticked={ticked} errors={shownErrors} onToggle={toggle} />
            <TermsLinks termsPath={own.termsPath} termsName={own.termsName} />
          </section>
        )}

        <SubmitButton sending={sending} label={isAccepting ? COPY.submit.accept : own.submitDecline} />
        {isAccepting && <p className={contactStyles.privacy}>{COPY.afterSubmit}</p>}
        {!isAccepting && <TermsLinks termsPath={own.termsPath} termsName={own.termsName} />}
        {isAccepting && (
          <RemovalAsk ask={fill(own.removal.ask, { name })} link={own.removal.askLink} onAsk={() => setDecision("decline")} />
        )}
      </form>
    </>
  );
}
