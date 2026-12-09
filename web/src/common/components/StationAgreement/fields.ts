// The station agreement form (/acord-statie/<code>/): its sections, with the same limits and rules the
// API enforces (backend services/station_agreements.py). Rendering and validation both read this.
import {
  checkField,
  isRequired,
  isVisible,
  type Errors,
  type FieldDef,
  type Values,
} from "@/components/Contact/schema";

export const OWNER_TYPES = ["company", "organization", "individual"] as const;
export type OwnerType = (typeof OWNER_TYPES)[number];
export type Decision = "accept" | "decline";

export const accepting = (values: Values) => values.decision !== "decline";
export const isEntity = (values: Values) => values.owner_type !== "individual";

export interface AgreementSection {
  /** Key of the section's heading in the copy. */
  title: "station" | "owner" | "representative" | "decline";
  showIf?: (values: Values) => boolean;
  fields: FieldDef[];
}

export const SECTIONS: AgreementSection[] = [
  {
    title: "station",
    showIf: accepting,
    fields: [
      { name: "station_name", type: "text", required: true, maxLength: 200 },
      { name: "station_website", type: "url", maxLength: 300, half: true },
      { name: "station_email", type: "email", maxLength: 254, half: true },
      { name: "stream_urls", type: "textarea", maxLength: 2000, rows: 3 },
    ],
  },
  {
    title: "owner",
    showIf: accepting,
    fields: [
      { name: "owner_type", type: "choice", required: true, options: OWNER_TYPES },
      { name: "legal_name", type: "text", required: true, maxLength: 200 },
      { name: "tax_id", type: "text", required: isEntity, showIf: isEntity, maxLength: 40, half: true },
      { name: "registration_number", type: "text", showIf: isEntity, maxLength: 80, half: true },
      { name: "address", type: "text", required: true, maxLength: 300 },
      { name: "country", type: "text", required: true, maxLength: 100 },
      { name: "music_licences", type: "textarea", maxLength: 1000, rows: 3 },
    ],
  },
  {
    title: "representative",
    fields: [
      { name: "representative_name", type: "text", required: true, maxLength: 100, half: true },
      {
        name: "representative_role",
        type: "text",
        required: (v) => accepting(v) && isEntity(v),
        maxLength: 100,
        half: true,
      },
      { name: "representative_email", type: "email", required: true, maxLength: 254, half: true },
      { name: "representative_phone", type: "tel", maxLength: 40, half: true },
    ],
  },
  {
    title: "decline",
    showIf: (v) => !accepting(v),
    fields: [{ name: "decline_reason", type: "textarea", maxLength: 2000, rows: 4 }],
  },
];

export const SIGNATURE_FIELD: FieldDef = { name: "signature", type: "text", required: true, maxLength: 100 };
export const NOTES_FIELD: FieldDef = { name: "notes", type: "textarea", maxLength: 2000, rows: 3 };

/** Every field the API accepts, in the order the form shows them. */
export const ALL_FIELDS: FieldDef[] = [...SECTIONS.flatMap((s) => s.fields), SIGNATURE_FIELD, NOTES_FIELD];

const sectionOf = new Map(SECTIONS.flatMap((s) => s.fields.map((f) => [f.name, s] as const)));

/** Shown and sent: its section is shown for these answers, and so is the field. */
export function isShown(field: FieldDef, values: Values): boolean {
  if (field === SIGNATURE_FIELD || field === NOTES_FIELD) return accepting(values);
  const section = sectionOf.get(field.name);
  return (!section?.showIf || section.showIf(values)) && isVisible(field, values);
}

/** Compares names as the API does: no case, diacritics or punctuation. "Ștefan Țurcanu-Mîndru" = "stefan turcanu mindru". */
export function normalizedName(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLocaleLowerCase("ro")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
}

export const consentErrorKey = (key: string) => `consent_${key}`;

export interface Choices {
  /** The platforms where the station may appear. */
  platforms: ReadonlySet<string>;
  /** The confirmations ticked. */
  consents: ReadonlySet<string>;
}

/** Errors for the shown fields, the signature, the platforms (at least one) and the confirmations (all). */
export function validateAgreement(values: Values, choices: Choices, consentKeys: readonly string[]): Errors {
  const errors: Errors = {};
  for (const field of ALL_FIELDS) {
    if (!isShown(field, values)) continue;
    const value = (values[field.name] ?? "").trim();
    if (!value) {
      if (isRequired(field, values)) errors[field.name] = { code: "required" };
      continue;
    }
    const error = checkField(field, value);
    if (error) errors[field.name] = error;
  }
  if (!accepting(values)) return errors;

  const signature = values.signature?.trim() ?? "";
  if (signature && !errors.signature && normalizedName(signature) !== normalizedName(values.representative_name ?? "")) {
    errors.signature = { code: "signature_mismatch" };
  }
  if (choices.platforms.size === 0) errors.platforms = { code: "platforms_required" };
  for (const key of consentKeys) {
    if (!choices.consents.has(key)) errors[consentErrorKey(key)] = { code: "consent_required" };
  }
  return errors;
}

const CODE = /^[a-z0-9]{6,32}$/;

/** The secret code from /acord-statie/<code>/, or ?cod=<code> where there is no Worker (astro dev). */
export function codeFromLocation(pathname: string, search: string): string | null {
  const fromPath = pathname.match(/^\/acord-statie\/([^/]+)\/?$/)?.[1];
  const code = fromPath ?? new URLSearchParams(search).get("cod");
  return code && CODE.test(code) ? code : null;
}
