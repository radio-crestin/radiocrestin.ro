// A station owner's page: the titular, its public contacts, a card per station, stations to add, the
// representative and the confirmations, in one form (ownerFields.ts; backend/docs/station-owner-agreements.md).
import React, { useEffect, useRef, useState } from "react";
import { CONTACT_COPY } from "@/components/Contact/copy";
import Field, { inputId } from "@/components/Contact/Field";
import ImagePicker from "@/components/Contact/ImagePicker";
import { fill, type FieldCopy } from "@/components/Contact/copyText";
import {
  isRequired,
  isVisible,
  NEW_STATION_SECTIONS,
  type Errors,
  type FieldDef,
  type Values,
} from "@/components/Contact/schema";
import contactStyles from "@/components/Contact/styles.module.scss";
import { agreementArtworkUrl, answerAgreement, type AgreementStation } from "@/services/agreement";
import ArtworkField, { type ArtworkChoice } from "./ArtworkField";
import StationCard from "./StationCard";
import StreamField from "./StreamField";
import WhatsAppField from "./WhatsAppField";
import {
  AGREEMENT_COPY as COPY,
  KIND_COPY,
  NEW_STATION_COPY,
  NEW_STATION_IMAGE_COPY,
  OWNER_COPY,
  byCount,
  fieldCopyFor,
} from "./copy";
import {
  accepting,
  NOTES_FIELD,
  newSessionId,
  touchedErrors,
  WHATSAPP_SAME,
  type Decision,
  type OwnerType,
} from "./fields";
import {
  afterRemoving,
  cardOf,
  CONTACT_FIELDS,
  fromOwnerServerErrors,
  hasOwnContacts,
  initialArtwork,
  newPrefix,
  OWN_CONTACTS,
  OWNER_PREFIX,
  ownerAnswerFields,
  ownerAnswerFiles,
  ownerFieldOrder,
  ownerInitialValues,
  ownerSection,
  scoped,
  STATION_FIELDS,
  stationPrefix,
  validateOwnerAgreement,
  withoutNewStation,
  type OwnerFormShape,
} from "./ownerFields";
import { ownerText } from "./pageCopy";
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
import type { FormProps } from "./SingleForm";
import styles from "./owner.module.scss";

const NO_STATIONS: never[] = [];
const STATION = KIND_COPY.station;

/** More than two stations start closed: their headers keep the page short, an error opens its card. */
const startOpen = (stations: readonly AgreementStation[]) =>
  new Set(stations.length <= 2 ? stations.map((s) => `station-${s.id}`) : []);

/** The titular's labels follow its type (a company's name, a person's); the rest is the station page's. */
function legalCopy(name: string, values: Values): FieldCopy {
  const byOwner = COPY.ownerFields[name];
  if (byOwner) return { label: byOwner[(values.owner_type as OwnerType) || "company"] ?? byOwner.company };
  return fieldCopyFor("station", name);
}

function artworkPreview(code: string, station: AgreementStation, choice: ArtworkChoice | undefined): string {
  if (choice?.kind === "new") return choice.preview;
  if (choice?.kind === "pending") return agreementArtworkUrl(code, "pending", station.id);
  return isOwnArtwork(station.thumbnail_url) ? station.thumbnail_url : "";
}

export default function OwnerForm({ code, page, onSent }: FormProps) {
  const stations = page.stations ?? [];
  const stationIds = stations.map((s) => s.id);
  const consentKeys = page.consents.map((c) => c.key);
  const maxNew = page.max_new_stations ?? 0;

  const [values, setValues] = useState<Values>(() => ownerInitialValues(page));
  const [artwork, setArtwork] = useState<Record<number, ArtworkChoice>>(() => initialArtwork(page));
  const [newCount, setNewCount] = useState(0);
  const [logos, setLogos] = useState<Record<string, File[]>>({});
  const [imageErrors, setImageErrors] = useState<Record<string, string | null>>({});
  const [ticked, setTicked] = useState<ReadonlySet<string>>(NONE);
  const [openCards, setOpenCards] = useState<ReadonlySet<string>>(() => startOpen(stations));
  const [submitted, setSubmitted] = useState(false);
  const [touched, setTouched] = useState<ReadonlySet<string>>(NONE);
  // The API's errors, shown until the next change; then the form's own checks take over again.
  const [serverErrors, setServerErrors] = useState<Errors | null>(null);
  const [sending, setSending] = useState(false);
  const [banner, setBanner] = useState<Banner | null>(null);
  const [pendingFocus, setPendingFocus] = useState<string | null>(null);
  // One id for this open page, kept with every answer sent from it (the answer's browser session).
  const [sessionId] = useState(newSessionId);
  const topRef = useRef<HTMLDivElement>(null);

  const fileCounts = Object.fromEntries(Object.entries(logos).map(([name, list]) => [name, list.length]));
  const shape: OwnerFormShape = { stationIds, newCount, ticked, consentKeys, fileCounts };
  const isAccepting = accepting(values);
  const found = validateOwnerAgreement(values, shape);
  // After the first save every error shows; before it, those of the fields the user has left, live.
  const shownErrors = serverErrors ?? (submitted ? found : touchedErrors(found, touched));
  const count = stations.length;

  // A field to focus once the render that shows it (its card opened, a new card added) is on the screen.
  useEffect(() => {
    if (!pendingFocus) return;
    focusField(pendingFocus);
    setPendingFocus(null);
  }, [pendingFocus]);

  function setValue(name: string, value: string) {
    setValues((current) => ({ ...current, [name]: value }));
    setServerErrors(null);
  }

  function markTouched(event: React.FocusEvent<HTMLFormElement>) {
    const left = leftField(event);
    if (left && !touched.has(left)) setTouched(new Set(touched).add(left));
  }

  function toggleConsent(key: string) {
    const next = new Set(ticked);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    setTicked(next);
    setServerErrors(null);
  }

  function toggleCard(card: string) {
    const next = new Set(openCards);
    if (next.has(card)) next.delete(card);
    else next.add(card);
    setOpenCards(next);
  }

  function setDecision(decision: Decision) {
    setValue("decision", decision);
    setBanner(null);
    topRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function changeArtwork(id: number, choice: ArtworkChoice) {
    setArtwork((current) => ({ ...current, [id]: choice }));
    setServerErrors(null);
  }

  function addStation() {
    setNewCount(newCount + 1);
    setPendingFocus(`${newPrefix(newCount)}station_name`);
  }

  function removeStation(n: number) {
    setValues((current) => withoutNewStation(current, n));
    setLogos((current) => withoutNewStation(current, n));
    setImageErrors((current) => withoutNewStation(current, n));
    setTouched(new Set([...touched].flatMap((name) => afterRemoving(name, n) ?? [])));
    setServerErrors((current) => current && withoutNewStation(current, n));
    setNewCount(newCount - 1);
  }

  /** Opens the card of the first error and focuses its field. */
  function reveal(errors: Errors) {
    const order = ownerFieldOrder(shape);
    const first = order.find((name) => errors[name]) ?? Object.keys(errors)[0];
    if (!first) return;
    const card = cardOf(first);
    if (card && !openCards.has(card)) setOpenCards(new Set(openCards).add(card));
    setPendingFocus(first);
  }

  async function onSubmit(event: React.SyntheticEvent) {
    event.preventDefault();
    setSubmitted(true);
    setServerErrors(null);
    if (Object.keys(found).length) {
      const onlyConsents = Object.keys(found).every((name) => name.startsWith("consent_"));
      setBanner(onlyConsents ? "consents" : "invalid");
      reveal(found);
      return;
    }

    setSending(true);
    setBanner(null);
    const fields = ownerAnswerFields(values, shape);
    const extra = isAccepting ? ownerAnswerFiles(artwork, logos, shape) : { fields: {}, files: [] };
    const consents = isAccepting ? consentKeys.filter((key) => ticked.has(key)) : [];
    const result = await answerAgreement(code, { ...fields, ...extra.fields }, consents, sessionId, extra.files);
    setSending(false);
    if (result.status === "ok") {
      onSent(result.page, fields.decision as Decision, fields.representative_email);
      return;
    }
    if (result.status === "invalid") {
      const errors = fromOwnerServerErrors(result.errors);
      setServerErrors(errors);
      setBanner("invalid");
      reveal(errors);
      return;
    }
    setBanner(result.status);
    topRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  /** One field of a group (`prefix`: "", `owner-`, `station-12-`, `new-0-`), named as the API names it. */
  function renderField(field: FieldDef, prefix: string, copy: FieldCopy) {
    const group = prefix ? scoped(values, prefix) : values;
    if (!isVisible(field, group)) return null;
    const name = prefix + field.name;
    let error = shownErrors[name];
    if (field.name === "stream_url" && error?.code === "invalid_url") error = { code: "invalid_stream_url" };
    const props = {
      field: { ...field, name },
      copy,
      value: values[name] ?? "",
      error: error ? errorText(error) : undefined,
      required: isRequired(field, group),
      onChange: (value: string) => setValue(name, value),
    };
    if (field.name === "stream_url") return <StreamField key={name} {...props} />;
    if (field.name === "whatsapp") {
      return (
        <WhatsAppField
          key={name}
          {...props}
          phone={values[`${prefix}phone`] ?? ""}
          sameAsPhone={values[prefix + WHATSAPP_SAME] === "1"}
          onSameAsPhoneChange={(same) => setValue(prefix + WHATSAPP_SAME, same ? "1" : "")}
          sameLabel={prefix === OWNER_PREFIX ? OWNER_COPY.whatsappSame : undefined}
        />
      );
    }
    if (field.type === "images") return renderLogo(name, copy);
    return <Field key={name} {...props} stations={NO_STATIONS} />;
  }

  /** A new station's logo: the contact form's picker. */
  function renderLogo(name: string, copy: FieldCopy) {
    const error = shownErrors[name] ?? (imageErrors[name] ? { code: imageErrors[name]! } : null);
    return (
      <div key={name} className={contactStyles.field} data-invalid={error ? "" : undefined}>
        <label className={contactStyles.label} htmlFor={inputId(name)}>
          {copy.label}
          <span className={contactStyles.optional}> {CONTACT_COPY.common.optional}</span>
        </label>
        {copy.hint && <p className={contactStyles.hint}>{copy.hint}</p>}
        <ImagePicker
          name={name}
          maxFiles={1}
          files={logos[name] ?? []}
          copy={NEW_STATION_IMAGE_COPY}
          onChange={(list) => {
            setLogos((current) => ({ ...current, [name]: list }));
            setServerErrors(null);
          }}
          onError={(code) => setImageErrors((current) => ({ ...current, [name]: code }))}
        />
        {error && (
          <p className={contactStyles.error} role="alert">
            {errorText(error)}
          </p>
        )}
      </div>
    );
  }

  const cardInvalid = (card: string) => Object.keys(shownErrors).some((name) => cardOf(name) === card);

  function renderStation(station: AgreementStation) {
    const prefix = stationPrefix(station.id);
    const card = `station-${station.id}`;
    const own = scoped(values, prefix);
    const title = own.name?.trim() || station.title;
    const artworkError = shownErrors[`${prefix}artwork`];
    return (
      <StationCard
        key={card}
        id={card}
        title={title}
        logoUrl={artworkPreview(code, station, artwork[station.id])}
        open={count === 1 ? null : openCards.has(card)}
        onToggle={() => toggleCard(card)}
        invalid={cardInvalid(card)}
      >
        {STATION_FIELDS.map((field) => (
          <React.Fragment key={field.name}>
            {renderField(field, prefix, fieldCopyFor("station", field.name))}
            {/* The logo sits right under the name: changing it is part of the details. */}
            {field.name === "name" && (
              <ArtworkField
                id={inputId(`${prefix}artwork`)}
                kind="station"
                name={title}
                currentUrl={isOwnArtwork(station.thumbnail_url) ? station.thumbnail_url : ""}
                editableUrl={(which) => agreementArtworkUrl(code, which, station.id)}
                choice={artwork[station.id] ?? { kind: "current" }}
                onChange={(choice) => changeArtwork(station.id, choice)}
                error={artworkError ? errorText(artworkError) : undefined}
              />
            )}
          </React.Fragment>
        ))}
        <label className={styles.own_contacts}>
          <input
            type="checkbox"
            name={prefix + OWN_CONTACTS}
            checked={hasOwnContacts(own)}
            onChange={(event) => setValue(prefix + OWN_CONTACTS, event.target.checked ? "1" : "")}
          />
          <span>
            {OWNER_COPY.ownContacts.label}
            <small>{OWNER_COPY.ownContacts.hint}</small>
          </span>
        </label>
        {hasOwnContacts(own) && CONTACT_FIELDS.map((field) => renderField(field, prefix, fieldCopyFor("station", field.name)))}
      </StationCard>
    );
  }

  function renderNewStation(n: number) {
    const prefix = newPrefix(n);
    const name = values[`${prefix}station_name`]?.trim();
    const title = name || (n === 0 ? OWNER_COPY.newStations.title : `${OWNER_COPY.newStations.title} ${n + 1}`);
    const [main, extra] = NEW_STATION_SECTIONS;
    return (
      <StationCard
        key={`new-${n}`}
        id={`new-${n}`}
        title={title}
        logoUrl=""
        open={null}
        onToggle={() => undefined}
        invalid={cardInvalid(`new-${n}`)}
        actions={
          <button
            type="button"
            className={styles.remove}
            onClick={() => removeStation(n)}
            aria-label={fill(OWNER_COPY.newStations.removeLabel, { name: title })}
          >
            {OWNER_COPY.newStations.remove}
          </button>
        }
      >
        {main.fields.map((field) => renderField(field, prefix, NEW_STATION_COPY[field.name]))}
        <p className={styles.subheading}>{OWNER_COPY.newStations.extra}</p>
        {extra.fields.map((field) => renderField(field, prefix, NEW_STATION_COPY[field.name]))}
      </StationCard>
    );
  }

  const legalFields = (title: "owner" | "representative" | "decline") =>
    ownerSection(title).fields.map((field) => renderField(field, "", legalCopy(field.name, values)));

  // The sections shown for this decision, numbered in order.
  const shown = isAccepting
    ? ["owner", "contacts", "stations", "representative", "confirm"]
    : ["representative", "decline"];
  const step = (title: string) => shown.indexOf(title) + 1;
  const section = (title: string, heading: string, hint: string | undefined, body: React.ReactNode) =>
    shown.includes(title) && (
      <section key={title} className={contactStyles.section} aria-labelledby={`agreement-section-${title}`}>
        <SectionHead step={step(title)} id={`agreement-section-${title}`} title={heading} hint={hint} />
        {body}
      </section>
    );

  return (
    <>
      <div ref={topRef} />
      <BannerAlert banner={banner} />

      <form className={contactStyles.form} onSubmit={onSubmit} onBlur={markTouched} noValidate>
        {!isAccepting && (
          <RemovalNotice
            title={STATION.removal.title}
            intro={ownerText(page, OWNER_COPY.removal.intro)}
            back={STATION.removal.back}
            onBack={() => setDecision("accept")}
          />
        )}

        {section(
          "owner",
          COPY.sections.owner.title,
          byCount(OWNER_COPY.sections.owner, count),
          <div className={contactStyles.fields}>{legalFields("owner")}</div>,
        )}

        {section(
          "contacts",
          OWNER_COPY.sections.contacts.title,
          byCount(OWNER_COPY.sections.contacts.hint, count),
          <div className={contactStyles.fields}>
            {CONTACT_FIELDS.map((field) => renderField(field, OWNER_PREFIX, OWNER_COPY.contactFields[field.name]))}
          </div>,
        )}

        {section(
          "stations",
          byCount(OWNER_COPY.sections.stations.title, count),
          byCount(OWNER_COPY.sections.stations.hint, count),
          <div className={styles.cards}>
            {stations.map(renderStation)}
            {Array.from({ length: newCount }, (_, n) => renderNewStation(n))}
            {maxNew > 0 && (
              <div className={styles.add}>
                {newCount === 0 && <p className={contactStyles.section_hint}>{OWNER_COPY.newStations.ask}</p>}
                {newCount < maxNew ? (
                  <button type="button" className={styles.add_button} onClick={addStation}>
                    <span aria-hidden="true">+</span> {OWNER_COPY.newStations.add}
                  </button>
                ) : (
                  <p className={contactStyles.section_hint}>
                    {fill(OWNER_COPY.newStations.full, { email: COPY.contactEmail })}
                  </p>
                )}
              </div>
            )}
          </div>,
        )}

        {section(
          "representative",
          COPY.sections.representative.title,
          OWNER_COPY.sections.representative,
          <div className={contactStyles.fields}>{legalFields("representative")}</div>,
        )}

        {section(
          "decline",
          COPY.sections.decline.title,
          undefined,
          <div className={contactStyles.fields}>{legalFields("decline")}</div>,
        )}

        {section(
          "confirm",
          COPY.sections.confirm.title,
          fill(COPY.sections.confirm.hint, { terms: STATION.termsName }),
          <>
            <div className={contactStyles.fields}>{renderField(NOTES_FIELD, "", fieldCopyFor("station", NOTES_FIELD.name))}</div>
            <Consents consents={page.consents} ticked={ticked} errors={shownErrors} onToggle={toggleConsent} />
            <TermsLinks termsPath={STATION.termsPath} termsName={STATION.termsName} />
          </>,
        )}

        <SubmitButton sending={sending} label={isAccepting ? COPY.submit.accept : STATION.submitDecline} />
        {isAccepting && <p className={contactStyles.privacy}>{COPY.afterSubmit}</p>}
        {!isAccepting && <TermsLinks termsPath={STATION.termsPath} termsName={STATION.termsName} />}
        {isAccepting && (
          <RemovalAsk
            ask={ownerText(page, OWNER_COPY.removal.ask)}
            link={STATION.removal.askLink}
            onAsk={() => setDecision("decline")}
          />
        )}
      </form>
    </>
  );
}
