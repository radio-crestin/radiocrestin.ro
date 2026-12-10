// A station owner's page: the titular, its public contacts, an open card per station (to remove one, or add new
// ones), the representative and the confirmations, in one form (ownerFields.ts; web/docs/design.md).
import React, { useEffect, useState } from "react";
import { fill, type FieldCopy } from "@/components/Contact/copyText";
import { isRequired, isVisible, NEW_STATION_FIELDS, type Errors, type FieldDef, type Values } from "@/components/Contact/schema";
import { agreementArtworkUrl, answerAgreement, type AgreementStation } from "@/services/agreement";
import ArtworkField, { type ArtworkChoice } from "./ArtworkField";
import FormField, { fieldId } from "./FormField";
import StationCard, { RemovedStationCard } from "./StationCard";
import StreamField from "./StreamField";
import WhatsAppField from "./WhatsAppField";
import { AGREEMENT_COPY as COPY, KIND_COPY, NEW_STATION_COPY, OWNER_COPY, byCount, fieldCopyFor, legalFieldCopy } from "./copy";
import { accepting, newSessionId, touchedErrors, WHATSAPP_SAME, type Decision } from "./fields";
import {
  afterRemoving,
  cardOf,
  CONTACT_FIELDS,
  fromOwnerServerErrors,
  initialArtwork,
  isRemoved,
  newPrefix,
  OWNER_PREFIX,
  ownerAnswerFields,
  ownerAnswerFiles,
  ownerContactPlaceholders,
  ownerFieldOrder,
  ownerInitialValues,
  ownerSection,
  REMOVE,
  scoped,
  STATION_FIELDS,
  stationPrefix,
  validateOwnerAgreement,
  withoutNewStation,
  type OwnerFormShape,
} from "./ownerFields";
import { ownerText } from "./pageCopy";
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
import type { FormProps } from "./SingleForm";

type FieldLook = { markOptional?: boolean; hideLabel?: boolean };
import styles from "./form.module.scss";

const STATION = KIND_COPY.station;
const NAME_FIELD = STATION_FIELDS[0];
const DETAIL_FIELDS = STATION_FIELDS.slice(1);
const NEW_NAME_FIELD = NEW_STATION_FIELDS.find((field) => field.name === "station_name")!;
const NEW_DETAIL_FIELDS = NEW_STATION_FIELDS.filter((field) => field.name !== "station_name" && field.type !== "images");
/** The owner's own contacts: the email on its row, the phone and WhatsApp side by side. */
const OWNER_CONTACT_FIELDS = CONTACT_FIELDS.map((field) => ({ ...field, half: field.name !== "public_email" }));

function currentLogo(code: string, station: AgreementStation, choice: ArtworkChoice | undefined): string {
  if (choice?.kind === "new") return choice.preview;
  if (choice?.kind === "pending") return agreementArtworkUrl(code, "pending", station.id);
  return isOwnArtwork(station.thumbnail_url) ? station.thumbnail_url : "";
}

/** The new logos chosen for stations to add, as the answer sends them (`new-<n>-logo`). */
const chosenLogos = (choices: Record<string, ArtworkChoice>): Record<string, Blob> =>
  Object.fromEntries(Object.entries(choices).flatMap(([name, choice]) => (choice.kind === "new" ? [[name, choice.logo]] : [])));

export default function OwnerForm({ code, page, onSent }: FormProps) {
  const stations = page.stations ?? [];
  const stationIds = stations.map((s) => s.id);
  const consentKeys = page.consents.map((c) => c.key);
  const maxNew = page.max_new_stations ?? 0;
  const count = stations.length;

  const [values, setValues] = useState<Values>(() => ownerInitialValues(page));
  const [artwork, setArtwork] = useState<Record<number, ArtworkChoice>>(() => initialArtwork(page));
  const [newCount, setNewCount] = useState(0);
  // The logos of stations to add, by their answer's name (`new-0-logo`).
  const [newLogos, setNewLogos] = useState<Record<string, ArtworkChoice>>({});
  const [ticked, setTicked] = useState<ReadonlySet<string>>(NONE);
  const [submitted, setSubmitted] = useState(false);
  const [touched, setTouched] = useState<ReadonlySet<string>>(NONE);
  // The API's errors, shown until the next change; then the form's own checks take over again.
  const [serverErrors, setServerErrors] = useState<Errors | null>(null);
  const [sending, setSending] = useState(false);
  const [banner, setBanner] = useState<Banner | null>(null);
  const [pendingFocus, setPendingFocus] = useState<string | null>(null);
  // One id for this open page, kept with every answer sent from it (the answer's browser session).
  const [sessionId] = useState(newSessionId);

  const logos = chosenLogos(newLogos);
  const fileCounts = Object.fromEntries(Object.keys(logos).map((name) => [name, 1]));
  const shape: OwnerFormShape = { stationIds, newCount, ticked, consentKeys, fileCounts };
  const isAccepting = accepting(values);
  const found = validateOwnerAgreement(values, shape);
  // After the first save every error shows; before it, those of the fields the user has left, live.
  const shownErrors = serverErrors ?? (submitted ? found : touchedErrors(found, touched));
  const placeholders = ownerContactPlaceholders(values);

  // A field to focus once the render that shows it (a card added, removed or back) is on the screen.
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

  function setDecision(decision: Decision) {
    setValue("decision", decision);
    setBanner(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function setRemoved(id: number, removed: boolean) {
    setValue(`${stationPrefix(id)}${REMOVE}`, removed ? "1" : "");
    // The focus stays on the card: on its way back once removed, on its remove button once back.
    setPendingFocus(`${stationPrefix(id)}${removed ? "undo" : "remove"}`);
  }

  function addStation() {
    setNewCount(newCount + 1);
    setPendingFocus(`${newPrefix(newCount)}station_name`);
  }

  function dropNewStation(n: number) {
    setValues((current) => withoutNewStation(current, n));
    setNewLogos((current) => withoutNewStation(current, n));
    setTouched(new Set([...touched].flatMap((name) => afterRemoving(name, n) ?? [])));
    setServerErrors((current) => current && withoutNewStation(current, n));
    setNewCount(newCount - 1);
    if (newCount - 1 < maxNew) setPendingFocus("add-station");
  }

  function revealFirst(errors: Errors) {
    const first = ownerFieldOrder(shape).find((name) => errors[name]) ?? Object.keys(errors)[0];
    if (first) setPendingFocus(first);
  }

  async function onSubmit(event: React.SyntheticEvent) {
    event.preventDefault();
    setSubmitted(true);
    setServerErrors(null);
    if (Object.keys(found).length) {
      const onlyConsents = Object.keys(found).every((name) => name.startsWith("consent_"));
      setBanner(onlyConsents ? "consents" : "invalid");
      revealFirst(found);
      return;
    }

    setSending(true);
    setBanner(null);
    const fields = ownerAnswerFields(values, shape);
    const extra = isAccepting ? ownerAnswerFiles(values, artwork, logos, shape) : { fields: {}, files: [] };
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
      revealFirst(errors);
      return;
    }
    setBanner(result.status);
  }

  /** One field of a group (`prefix`: "", `owner-`, `station-12-`, `new-0-`), named as the API names it. */
  function renderField(field: FieldDef, prefix: string, copy: FieldCopy, look: FieldLook = {}) {
    const group = prefix ? scoped(values, prefix) : values;
    if (!isVisible(field, group)) return null;
    const name = prefix + field.name;
    const props = {
      field: { ...field, name },
      copy,
      value: values[name] ?? "",
      error: shownError(field, shownErrors[name]),
      required: isRequired(field, group),
      onChange: (value: string) => setValue(name, value),
      ...look,
    };
    if (field.name === "stream_url") return <StreamField key={name} {...props} />;
    if (field.name === "whatsapp" && prefix === OWNER_PREFIX) {
      return (
        <WhatsAppField
          key={name}
          {...props}
          phone={values[`${prefix}phone`] ?? ""}
          sameAsPhone={values[prefix + WHATSAPP_SAME] === "1"}
          onSameAsPhoneChange={(same) => setValue(prefix + WHATSAPP_SAME, same ? "1" : "")}
        />
      );
    }
    return <FormField key={name} {...props} />;
  }

  const cardInvalid = (card: string) => Object.keys(shownErrors).some((name) => cardOf(name) === card);
  // The reason's section title is its label.
  const legalFields = (title: "owner" | "representative" | "decline") =>
    ownerSection(title).fields.map((field) =>
      renderField(field, "", legalFieldCopy("station", field.name, values.owner_type ?? ""), {
        hideLabel: title === "decline",
      }),
    );

  /** A station's own contacts: always there; empty, they show the owner's in grey. */
  function stationContacts(prefix: string) {
    const { fields, hint } = OWNER_COPY.stationContacts;
    return (
      <div className={styles.contacts}>
        {CONTACT_FIELDS.map((field) => {
          const copy = fields[field.name];
          const placeholder = placeholders[field.name] || copy.placeholder;
          return renderField(field, prefix, { ...copy, placeholder }, { markOptional: false });
        })}
        <p className={styles.hint}>{hint}</p>
      </div>
    );
  }

  function renderStation(station: AgreementStation) {
    const prefix = stationPrefix(station.id);
    const card = `station-${station.id}`;
    const title = scoped(values, prefix).name?.trim() || station.title;
    const logo = currentLogo(code, station, artwork[station.id]);
    if (isRemoved(values, station.id)) {
      return (
        <RemovedStationCard
          key={card}
          id={card}
          title={title}
          logoUrl={logo}
          note={OWNER_COPY.station.removed}
          undo={{
            label: OWNER_COPY.station.undo,
            ariaLabel: fill(OWNER_COPY.station.undoLabel, { name: title }),
            onUndo: () => setRemoved(station.id, false),
          }}
        />
      );
    }
    const artworkError = shownErrors[`${prefix}artwork`];
    return (
      <StationCard
        key={card}
        id={card}
        invalid={cardInvalid(card)}
        remove={
          count > 1
            ? {
                label: OWNER_COPY.station.remove,
                ariaLabel: fill(OWNER_COPY.station.removeLabel, { name: title }),
                onRemove: () => setRemoved(station.id, true),
              }
            : undefined
        }
      >
        {renderField(NAME_FIELD, prefix, fieldCopyFor("station", "name"))}
        <ArtworkField
          id={fieldId(`${prefix}artwork`)}
          kind="station"
          name={title}
          currentUrl={isOwnArtwork(station.thumbnail_url) ? station.thumbnail_url : ""}
          editableUrl={(which) => agreementArtworkUrl(code, which, station.id)}
          choice={artwork[station.id] ?? { kind: "current" }}
          onChange={(choice) => {
            setArtwork((current) => ({ ...current, [station.id]: choice }));
            setServerErrors(null);
          }}
          error={artworkError ? errorText(artworkError) : undefined}
        />
        <Grid>
          {DETAIL_FIELDS.map((field) => renderField(field, prefix, fieldCopyFor("station", field.name)))}
          {stationContacts(prefix)}
        </Grid>
      </StationCard>
    );
  }

  function renderNewStation(n: number) {
    const prefix = newPrefix(n);
    const card = `new-${n}`;
    const logoName = `${prefix}logo`;
    const name = values[`${prefix}station_name`]?.trim() || OWNER_COPY.newStations.tag;
    const logoError = shownErrors[logoName];
    return (
      <StationCard
        key={card}
        id={card}
        tag={OWNER_COPY.newStations.tag}
        invalid={cardInvalid(card)}
        remove={{
          label: OWNER_COPY.station.remove,
          ariaLabel: fill(OWNER_COPY.newStations.removeLabel, { name }),
          onRemove: () => dropNewStation(n),
        }}
      >
        {renderField(NEW_NAME_FIELD, prefix, NEW_STATION_COPY.station_name)}
        <ArtworkField
          id={fieldId(logoName)}
          kind="station"
          name={name}
          currentUrl=""
          choice={newLogos[logoName] ?? { kind: "current" }}
          onChange={(choice) => {
            setNewLogos((current) => ({ ...current, [logoName]: choice }));
            setServerErrors(null);
          }}
          error={logoError ? errorText(logoError) : undefined}
        />
        <Grid>{NEW_DETAIL_FIELDS.map((field) => renderField(field, prefix, NEW_STATION_COPY[field.name]))}</Grid>
      </StationCard>
    );
  }

  if (!isAccepting) {
    return (
      <form className={styles.sections} onSubmit={onSubmit} onBlur={markTouched} noValidate>
        <RemovalNotice
          title={byCount(OWNER_COPY.removal.title, count)}
          intro={ownerText(page, OWNER_COPY.removal.intro)}
          back={COPY.removalBack}
          onBack={() => setDecision("accept")}
        />
        <Section id="representative" title={COPY.sections.representative.title} hint={OWNER_COPY.sections.representative}>
          <Card>
            <Grid>{legalFields("representative")}</Grid>
          </Card>
        </Section>
        <Section id="decline" title={COPY.sections.decline.title}>
          <Card>
            <Grid>{legalFields("decline")}</Grid>
          </Card>
        </Section>
        <SaveBlock sending={sending} label={STATION.submitDecline} banner={bannerShown(banner, shownErrors)} />
      </form>
    );
  }

  return (
    <form className={styles.sections} onSubmit={onSubmit} onBlur={markTouched} noValidate>
      <Section id="owner" title={COPY.sections.owner.title} hint={byCount(OWNER_COPY.sections.owner, count)}>
        <Card foot={COPY.sections.owner.foot}>
          <Grid>{legalFields("owner")}</Grid>
        </Card>
      </Section>

      <Section
        id="contacts"
        title={OWNER_COPY.sections.contacts.title}
        hint={byCount(OWNER_COPY.sections.contacts.hint, count)}
      >
        <Card>
          <Grid>
            {OWNER_CONTACT_FIELDS.map((field) =>
              renderField(field, OWNER_PREFIX, OWNER_COPY.contactFields[field.name]),
            )}
          </Grid>
        </Card>
      </Section>

      <Section
        id="stations"
        title={byCount(OWNER_COPY.sections.stations.title, count)}
        hint={byCount(OWNER_COPY.sections.stations.hint, count)}
      >
        <div className={styles.stations}>
          {stations.map(renderStation)}
          {Array.from({ length: newCount }, (_, n) => renderNewStation(n))}
          {maxNew > 0 &&
            (newCount < maxNew ? (
              <button type="button" id={fieldId("add-station")} className={styles.add_station} onClick={addStation}>
                <span aria-hidden="true">+</span>
                {OWNER_COPY.newStations.add}
              </button>
            ) : (
              <p className={styles.hint}>{fill(OWNER_COPY.newStations.full, { max: maxNew, email: COPY.contactEmail })}</p>
            ))}
        </div>
      </Section>

      <Section id="representative" title={COPY.sections.representative.title} hint={OWNER_COPY.sections.representative}>
        <Card>
          <Grid>{legalFields("representative")}</Grid>
        </Card>
      </Section>

      <Section id="confirm" title={COPY.sections.confirm.title} hint={COPY.sections.confirm.hint}>
        <Consents
          consents={page.consents}
          ticked={ticked}
          errors={shownErrors}
          onToggle={toggleConsent}
          termsPath={STATION.termsPath}
          termsName={STATION.termsName}
        />
      </Section>

      <SaveBlock sending={sending} label={COPY.submit.accept} banner={bannerShown(banner, shownErrors)}>
        <p>{STATION.afterSubmit}</p>
        <RemovalAsk
          ask={byCount(OWNER_COPY.removal.ask, count)}
          link={byCount(OWNER_COPY.removal.askLink, count)}
          onAsk={() => setDecision("decline")}
        />
      </SaveBlock>
    </form>
  );
}
