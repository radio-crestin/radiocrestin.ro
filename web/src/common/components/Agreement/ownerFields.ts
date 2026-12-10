// A station owner's page (backend/docs/station-owner-agreements.md): one form for the owner and all its
// stations. Its answers live in one map keyed by the names the API takes: the titular's and the representative's
// fields as on the single station's page (`legal_name`, …), the owner's public contacts (`owner-<field>`), each
// station's details (`station-<id>-<field>`) and the stations to add (`new-<n>-<field>`). Rendering, validation,
// the answer and the API's errors all read this.
import {
  isVisible,
  NEW_STATION_FIELDS,
  validateNewStation,
  withScheme,
  type Errors,
  type FieldDef,
  type Values,
} from "@/components/Contact/schema";
import type { AgreementPage, AnswerFile } from "@/services/agreement";
import type { ArtworkChoice } from "./ArtworkField";
import {
  accepting,
  consentErrorKey,
  consentErrors,
  CONTACT_NAMES,
  DEFAULT_COUNTRY,
  fieldError,
  isShown,
  sectionsFor,
  WHATSAPP_SAME,
  whatsappIsPhone,
  type AgreementSection,
} from "./fields";

/** The new format: a station agreement whose API sends the owner's stations (an older API doesn't). */
export const isOwnerPage = (page: AgreementPage) => page.kind === "station" && Array.isArray(page.stations);

const SUBJECT_FIELDS = sectionsFor("station").find((section) => section.title === "subject")!.fields;
const subjectField = (name: string, overrides: Partial<FieldDef> = {}): FieldDef => ({
  ...SUBJECT_FIELDS.find((field) => field.name === name)!,
  ...overrides,
});

/** A station's details, with the single station's page's limits; its logo comes right after the name. */
export const STATION_FIELDS: FieldDef[] = ["name", "stream_url", "website", "facebook"].map((name) => subjectField(name));

/** The owner's public contacts, for every station's listeners, and a station's own, which override them. */
export const CONTACT_FIELDS: FieldDef[] = CONTACT_NAMES.map((name) => subjectField(name));

/** The titular, the representative and a removal's reason, as on the single station's page. */
export const ownerSection = (title: AgreementSection["title"]): AgreementSection =>
  sectionsFor("station").find((section) => section.title === title)!;
const LEGAL_FIELDS: FieldDef[] = (["owner", "representative", "decline"] as const).flatMap(
  (title) => ownerSection(title).fields,
);

export const OWNER_PREFIX = "owner-";
export const stationPrefix = (id: number) => `station-${id}-`;
export const newPrefix = (n: number) => `new-${n}-`;

/** A station the owner asks to take out (`station-<id>-remove=1`): nothing else of it is checked or sent. */
export const REMOVE = "remove";
export const isRemoved = (values: Values, id: number) => values[`${stationPrefix(id)}${REMOVE}`] === "1";

/** One group's answers, by their own names: scoped(values, "station-12-").name is `station-12-name`. */
export function scoped<T>(record: Record<string, T>, prefix: string): Record<string, T> {
  const entries = Object.entries(record).filter(([key]) => key.startsWith(prefix));
  return Object.fromEntries(entries.map(([key, value]) => [key.slice(prefix.length), value]));
}

const prefixed = <T>(record: Record<string, T>, prefix: string): Record<string, T> =>
  Object.fromEntries(Object.entries(record).map(([key, value]) => [prefix + key, value]));

const sameAsPhone = (values: Values) => (values.whatsapp && values.whatsapp === values.phone ? "1" : "");

/** The page's starting answers: the owner's contacts, each station's details (and removal), the last decision. */
export function ownerInitialValues(page: AgreementPage): Values {
  const owner = page.owner?.values ?? {};
  const values: Values = {
    ...page.values,
    country: page.values.country || DEFAULT_COUNTRY,
    decision: page.answer?.decision ?? "accept",
    ...prefixed({ ...owner, [WHATSAPP_SAME]: sameAsPhone(owner) }, OWNER_PREFIX),
  };
  for (const station of page.stations ?? []) {
    Object.assign(values, prefixed({ ...station.values, [REMOVE]: station.remove ? "1" : "" }, stationPrefix(station.id)));
  }
  return values;
}

/** The new logo sent before and not reviewed yet stays chosen; otherwise the current one. */
export function initialArtwork(page: AgreementPage): Record<number, ArtworkChoice> {
  return Object.fromEntries(
    (page.stations ?? []).map((station) => [station.id, { kind: station.artwork?.pending ? "pending" : "current" }]),
  );
}

/** What a station's empty contact shows in grey: the owner's value as typed now (WhatsApp on its phone counts). */
export function ownerContactPlaceholders(values: Values): Record<string, string> {
  const owner = scoped(values, OWNER_PREFIX);
  return {
    public_email: owner.public_email?.trim() ?? "",
    phone: owner.phone?.trim() ?? "",
    whatsapp: (whatsappIsPhone(owner) ? owner.phone : owner.whatsapp)?.trim() ?? "",
  };
}

/** What the form holds besides its answers. */
export interface OwnerFormShape {
  stationIds: readonly number[];
  /** Stations to add, `new-0-…` to `new-<newCount - 1>-…`. */
  newCount: number;
  ticked: ReadonlySet<string>;
  consentKeys: readonly string[];
  /** How many logos each station to add holds (`new-<n>-logo`). */
  fileCounts?: Record<string, number>;
}

const range = (count: number) => Array.from({ length: count }, (_, n) => n);

function groupErrors(fields: FieldDef[], values: Values): Errors {
  const errors: Errors = {};
  for (const field of fields) {
    const error = fieldError(field, values);
    if (error) errors[field.name] = error;
  }
  return errors;
}

/** Errors by the API's names: the shown legal fields; to accept, also every kept station's, the new ones' and
 * the confirmations. */
export function validateOwnerAgreement(values: Values, form: OwnerFormShape): Errors {
  const errors = groupErrors(
    LEGAL_FIELDS.filter((field) => isShown("station", field, values)),
    values,
  );
  if (!accepting(values)) return errors;
  Object.assign(errors, prefixed(groupErrors(CONTACT_FIELDS, scoped(values, OWNER_PREFIX)), OWNER_PREFIX));
  for (const id of form.stationIds) {
    if (isRemoved(values, id)) continue;
    const station = scoped(values, stationPrefix(id));
    Object.assign(errors, prefixed(groupErrors([...STATION_FIELDS, ...CONTACT_FIELDS], station), stationPrefix(id)));
  }
  for (const n of range(form.newCount)) {
    const prefix = newPrefix(n);
    const station = validateNewStation(scoped(values, prefix), scoped(form.fileCounts ?? {}, prefix));
    Object.assign(errors, prefixed(station, prefix));
  }
  return { ...errors, ...consentErrors(form.ticked, form.consentKeys) };
}

const clean = (field: FieldDef, value = "") => {
  const trimmed = value.trim();
  return field.type === "url" && trimmed ? withScheme(trimmed) : trimmed;
};

const groupAnswer = (fields: FieldDef[], values: Values): Record<string, string> =>
  Object.fromEntries(fields.map((field) => [field.name, clean(field, values[field.name])]));

/** Public contacts as sent (empty: a station uses the owner's); WhatsApp on the phone is the phone. */
function contactAnswer(values: Values): Record<string, string> {
  const answer = groupAnswer(CONTACT_FIELDS, values);
  if (whatsappIsPhone(values)) answer.whatsapp = answer.phone;
  return answer;
}

/** What the API receives (the new format, with `stations`): trimmed, links with https://. */
export function ownerAnswerFields(values: Values, form: Pick<OwnerFormShape, "stationIds" | "newCount">): Record<string, string> {
  const fields: Record<string, string> = {
    decision: values.decision || "accept",
    stations: form.stationIds.join(","),
  };
  for (const field of LEGAL_FIELDS) {
    if (isShown("station", field, values)) fields[field.name] = clean(field, values[field.name]);
  }
  if (!accepting(values)) return fields;
  Object.assign(fields, prefixed(contactAnswer(scoped(values, OWNER_PREFIX)), OWNER_PREFIX));
  for (const id of form.stationIds) {
    const station = scoped(values, stationPrefix(id));
    const answer = isRemoved(values, id)
      ? { [REMOVE]: "1" }
      : { ...groupAnswer(STATION_FIELDS, station), ...contactAnswer(station) };
    Object.assign(fields, prefixed(answer, stationPrefix(id)));
  }
  for (const n of range(form.newCount)) {
    const station = scoped(values, newPrefix(n));
    const shown = NEW_STATION_FIELDS.filter((field) => field.type !== "images" && isVisible(field, station));
    Object.assign(fields, prefixed(groupAnswer(shown, station), newPrefix(n)));
  }
  return fields;
}

/** The files and flags the logos add: a kept station's new logo, or keep the one sent before; a new station's. */
export function ownerAnswerFiles(
  values: Values,
  artwork: Record<number, ArtworkChoice>,
  logos: Record<string, Blob>,
  form: Pick<OwnerFormShape, "stationIds" | "newCount">,
): { fields: Record<string, string>; files: AnswerFile[] } {
  const fields: Record<string, string> = {};
  const files: AnswerFile[] = [];
  for (const id of form.stationIds) {
    if (isRemoved(values, id)) continue;
    const choice = artwork[id];
    if (choice?.kind === "new") files.push({ name: `${stationPrefix(id)}artwork`, file: choice.logo, filename: "sigla.png" });
    else if (choice?.kind === "pending") fields[`${stationPrefix(id)}artwork_keep`] = "1";
  }
  for (const n of range(form.newCount)) {
    const logo = logos[`${newPrefix(n)}logo`];
    if (logo) files.push({ name: `${newPrefix(n)}logo`, file: logo, filename: "sigla.png" });
  }
  return { fields, files };
}

const GROUP = /^(owner|station-\d+|new-\d+)-(.+)$/;

/** The definition behind an answer's name: `station-12-stream_url` is the stream's field. */
export function fieldByName(name: string): FieldDef | undefined {
  const match = name.match(GROUP);
  if (!match) return LEGAL_FIELDS.find((field) => field.name === name);
  const [, group, own] = match;
  const fields =
    group === "owner" ? CONTACT_FIELDS : group.startsWith("station-") ? [...STATION_FIELDS, ...CONTACT_FIELDS] : NEW_STATION_FIELDS;
  return fields.find((field) => field.name === own);
}

/** The card that holds a field (`station-12`, `new-0`), or null for the page's own sections. */
export function cardOf(name: string): string | null {
  return name.match(/^(station-\d+|new-\d+)-/)?.[1] ?? null;
}

/** The API's {field: code} errors as the form shows them, with the limits "too long" mentions. */
export function fromOwnerServerErrors(serverErrors: Record<string, string>): Errors {
  const errors: Errors = {};
  for (const [name, code] of Object.entries(serverErrors)) {
    if (name === "consents") continue;
    if (name.startsWith("consent_")) {
      errors[name] = { code: "consent_required" };
      continue;
    }
    const max = fieldByName(name)?.maxLength;
    errors[name] = code === "too_long" && max ? { code, params: { max } } : { code: String(code) };
  }
  return errors;
}

/** Every field's name in the page's order: the titular, the contacts, the stations, the new ones, the rest. */
export function ownerFieldOrder(form: Pick<OwnerFormShape, "stationIds" | "newCount" | "consentKeys">): string[] {
  const names = (title: AgreementSection["title"]) => ownerSection(title).fields.map((field) => field.name);
  const station = (id: number) =>
    [...STATION_FIELDS, ...CONTACT_FIELDS]
      .flatMap((field) => (field.name === "name" ? ["name", "artwork"] : [field.name]))
      .map((name) => stationPrefix(id) + name);
  return [
    ...names("owner"),
    ...CONTACT_FIELDS.map((field) => OWNER_PREFIX + field.name),
    ...form.stationIds.flatMap(station),
    ...range(form.newCount).flatMap((n) => NEW_STATION_FIELDS.map((field) => newPrefix(n) + field.name)),
    ...names("representative"),
    ...names("decline"),
    ...form.consentKeys.map(consentErrorKey),
  ];
}

/** A name once new station `removed` is gone: the ones after it move up (`new-3-x` is `new-2-x`); null for its own. */
export function afterRemoving(name: string, removed: number): string | null {
  const match = name.match(/^new-(\d+)-(.+)$/);
  if (!match) return name;
  const n = Number(match[1]);
  if (n === removed) return null;
  return n > removed ? `${newPrefix(n - 1)}${match[2]}` : name;
}

/** A record keyed by names (answers, errors, files) once new station `removed` is gone. */
export function withoutNewStation<T>(record: Record<string, T>, removed: number): Record<string, T> {
  const entries = Object.entries(record).flatMap(([name, value]) => {
    const renamed = afterRemoving(name, removed);
    return renamed === null ? [] : [[renamed, value] as const];
  });
  return Object.fromEntries(entries);
}
