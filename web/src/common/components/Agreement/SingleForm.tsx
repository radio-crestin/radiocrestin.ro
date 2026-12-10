// The form of one party: a music producer, or a station when the API is older than the owner's page
// (it sends no `stations`). Its fields are the API's own names (fields.ts); its look is the owner's page's.
import React, { useState } from "react";
import type { FieldCopy } from "@/components/Contact/copyText";
import { isRequired, withScheme, type Errors, type FieldDef, type Values } from "@/components/Contact/schema";
import { agreementArtworkUrl, answerAgreement, type AgreementPage, type AnswerFile } from "@/services/agreement";
import ArtworkField, { type ArtworkChoice } from "./ArtworkField";
import FormField, { fieldId } from "./FormField";
import StreamField from "./StreamField";
import WhatsAppField from "./WhatsAppField";
import { AGREEMENT_COPY as COPY, KIND_COPY, fieldCopyFor, legalFieldCopy } from "./copy";
import {
  accepting,
  allFields,
  consentErrorKey,
  CONTACT_NAMES,
  countryOf,
  isShown,
  newSessionId,
  sectionsFor,
  touchedErrors,
  validateAgreement,
  WHATSAPP_FIELD,
  WHATSAPP_SAME,
  whatsappIsPhone,
  type AgreementSection,
  type Decision,
  type Kind,
} from "./fields";
import {
  bannerShown,
  Card,
  Consents,
  errorText,
  focusField,
  Grid,
  isOwnArtwork,
  leftField,
  NONE,
  RemovalAsk,
  RemovalNotice,
  SaveBlock,
  Section,
  shownError,
  type Banner,
} from "./parts";
import styles from "./form.module.scss";

export interface FormProps {
  code: string;
  page: AgreementPage;
  /** The answer was saved: the API's page after it, and where its copy went. */
  onSent: (page: AgreementPage, decision: Decision, email: string) => void;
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

/** The form's order: the sections (the logo right after the name), then the confirmations. */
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
  if (accepting(values)) fields.country = countryOf(values);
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

  const kind: Kind = page.kind === "producer" ? "producer" : "station";
  const own = KIND_COPY[kind];
  const consentKeys = page.consents.map((c) => c.key);
  const name = page.subject.title;
  const thumbnail = page.subject.thumbnail_url;
  const isAccepting = accepting(values);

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
    window.scrollTo({ top: 0, behavior: "smooth" });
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
    const consents = isAccepting ? consentKeys.filter((key) => ticked.has(key)) : [];
    const artwork = isAccepting ? artworkAnswer(artworkChoice) : { fields: {}, files: [] };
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
  }

  // After the first save every error shows; before it, those of the fields the user has left, live.
  const shownErrors = submitted ? errors : touchedErrors(validateAgreement(kind, values, ticked, consentKeys), touched);

  function renderField(field: FieldDef, copy: FieldCopy, hideLabel = false) {
    if (!isShown(kind, field, values)) return null;
    const props = {
      field,
      copy,
      value: values[field.name] ?? "",
      error: shownError(field, shownErrors[field.name]),
      required: isRequired(field, values),
      onChange: (value: string) => setValue(field.name, value),
      hideLabel,
    };
    if (field.name === "stream_url") return <StreamField key={field.name} {...props} />;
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
    return <FormField key={field.name} {...props} />;
  }

  const section = (title: AgreementSection["title"]) => sectionsFor(kind).find((s) => s.title === title)!;
  // The reason's section title is its label.
  const legalFields = (title: "owner" | "representative" | "decline") =>
    section(title).fields.map((field) =>
      renderField(field, legalFieldCopy(kind, field.name, values.owner_type ?? ""), title === "decline"),
    );

  /** The station's or the producer's own details: the name, its logo under it, then the rest. */
  function subjectFields() {
    const [nameField, ...rest] = section("subject").fields;
    const isContact = (field: FieldDef) => kind === "station" && CONTACT_NAMES.includes(field.name);
    return (
      <div className={styles.stack}>
        {renderField(nameField, fieldCopyFor(kind, "name"))}
        <ArtworkField
          id={fieldId("artwork")}
          kind={kind}
          name={name}
          currentUrl={isOwnArtwork(thumbnail) ? thumbnail : ""}
          editableUrl={(which) => agreementArtworkUrl(code, which)}
          choice={artworkChoice}
          onChange={changeArtwork}
          error={shownErrors.artwork ? errorText(shownErrors.artwork) : undefined}
        />
        <Grid>
          {rest.filter((field) => !isContact(field)).map((field) => renderField(field, fieldCopyFor(kind, field.name)))}
          {kind === "station" && (
            <div className={styles.contacts}>
              {rest.filter(isContact).map((field) => renderField(field, fieldCopyFor(kind, field.name)))}
            </div>
          )}
        </Grid>
      </div>
    );
  }

  if (!isAccepting) {
    return (
      <form className={styles.sections} onSubmit={onSubmit} onBlur={markTouched} noValidate>
        <RemovalNotice
          title={own.removal.title}
          intro={own.removal.intro}
          back={COPY.removalBack}
          onBack={() => setDecision("accept")}
        />
        <Section id="representative" title={COPY.sections.representative.title} hint={own.representativeHint}>
          <Card>
            <Grid>{legalFields("representative")}</Grid>
          </Card>
        </Section>
        <Section id="decline" title={COPY.sections.decline.title}>
          <Card>
            <Grid>{legalFields("decline")}</Grid>
          </Card>
        </Section>
        <SaveBlock sending={sending} label={own.submitDecline} banner={bannerShown(banner, shownErrors)} />
      </form>
    );
  }

  return (
    <form className={styles.sections} onSubmit={onSubmit} onBlur={markTouched} noValidate>
      <Section id="subject" title={own.subject.title} hint={own.subject.hint}>
        <Card>{subjectFields()}</Card>
      </Section>

      <Section id="owner" title={COPY.sections.owner.title} hint={own.ownerHint}>
        <Card foot={COPY.sections.owner.foot}>
          <Grid>{legalFields("owner")}</Grid>
        </Card>
      </Section>

      <Section id="representative" title={COPY.sections.representative.title} hint={own.representativeHint}>
        <Card>
          <Grid>{legalFields("representative")}</Grid>
        </Card>
      </Section>

      <Section id="confirm" title={COPY.sections.confirm.title} hint={COPY.sections.confirm.hint}>
        <Consents
          consents={page.consents}
          ticked={ticked}
          errors={shownErrors}
          onToggle={toggle}
          termsPath={own.termsPath}
          termsName={own.termsName}
        />
      </Section>

      <SaveBlock sending={sending} label={COPY.submit.accept} banner={bannerShown(banner, shownErrors)}>
        <p>{own.afterSubmit}</p>
        <RemovalAsk ask={own.removal.ask} link={own.removal.askLink} onAsk={() => setDecision("decline")} />
      </SaveBlock>
    </form>
  );
}
