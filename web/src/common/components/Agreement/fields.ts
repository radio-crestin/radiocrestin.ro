// The agreement form (/actualizare-radio/<slug>/<code>/ for a station, /actualizare-producator/… for a music
// producer): its sections, with the same limits and rules the API enforces (backend services/agreements.py).
// Rendering and validation both read this.
import {
  checkField,
  isRequired,
  isVisible,
  withScheme,
  type Errors,
  type FieldDef,
  type FieldError,
  type Values,
} from "@/components/Contact/schema";

/** The titular's kinds, the most common first (as the page shows them). */
export const OWNER_TYPES = ["organization", "individual", "company"] as const;
export type OwnerType = (typeof OWNER_TYPES)[number];
export type Decision = "accept" | "decline";
export type Kind = "station" | "producer";

export const accepting = (values: Values) => values.decision !== "decline";
export const isEntity = (values: Values) => values.owner_type !== "individual";

export interface AgreementSection {
  /** Key of the section's heading in the copy. */
  title: "subject" | "owner" | "representative" | "decline";
  showIf?: (values: Values) => boolean;
  fields: FieldDef[];
}

/** A station's stream address (required), its public phones and Facebook page; a producer's songs (required). */
export const STREAM_FIELD: FieldDef = { name: "stream_url", type: "url", required: true, maxLength: 500 };
export const WHATSAPP_FIELD: FieldDef = { name: "whatsapp", type: "tel", maxLength: 40 };
/** The public contacts: the page shows them three to a row. */
export const CONTACT_NAMES = ["public_email", "phone", "whatsapp"];
const OWN_FIELDS: Record<Kind, FieldDef[]> = {
  station: [
    STREAM_FIELD,
    { name: "website", type: "url", maxLength: 300, half: true },
    { name: "facebook", type: "url", maxLength: 300, half: true },
    { name: "public_email", type: "email", maxLength: 254 },
    { name: "phone", type: "tel", maxLength: 40 },
    WHATSAPP_FIELD,
  ],
  producer: [
    { name: "website", type: "url", maxLength: 300, half: true },
    { name: "public_email", type: "email", maxLength: 254, half: true },
    { name: "catalogue", type: "textarea", required: true, maxLength: 2000, rows: 4 },
  ],
};

/** The titular's country when the API sends none (it starts from the API's value; sent as typed). */
export const DEFAULT_COUNTRY = "România";

export function sectionsFor(kind: Kind): AgreementSection[] {
  return [
    {
      title: "subject",
      showIf: accepting,
      fields: [{ name: "name", type: "text", required: true, maxLength: 200 }, ...OWN_FIELDS[kind]],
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
        // The evidence of the rights the confirmation speaks of (UCMR-ADA, CREDIDAM… or "only our own").
        { name: "rights_info", type: "textarea", maxLength: 1000, rows: 3 },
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
}

/** Every field the API accepts for this kind, in the order the form shows them. */
export const allFields = (kind: Kind): FieldDef[] => sectionsFor(kind).flatMap((s) => s.fields);

/** Shown and sent: its section is shown for these answers, and so is the field. */
export function isShown(kind: Kind, field: FieldDef, values: Values): boolean {
  const section = sectionsFor(kind).find((s) => s.fields.some((f) => f.name === field.name));
  return (!section?.showIf || section.showIf(values)) && isVisible(field, values);
}

export const consentErrorKey = (key: string) => `consent_${key}`;

/** The form's own value (never sent): WhatsApp is on the station's phone number. */
export const WHATSAPP_SAME = "whatsapp_same";
export const whatsappIsPhone = (values: Values) => values[WHATSAPP_SAME] === "1";

const PHONE = /^\+?[\d\s().\-/]+$/;
const FACEBOOK_HOSTS = ["facebook.com", "fb.com", "fb.me"];

/** A phone number as people write it: digits, spaces, + - . ( ) /, with 6 to 15 digits (as the API checks). */
export function isPhone(value: string): boolean {
  const digits = value.replace(/\D/g, "").length;
  return PHONE.test(value) && digits >= 6 && digits <= 15;
}

/** A Facebook page's address: facebook.com/<page>, with or without https:// and www. or m. */
export function isFacebookPage(value: string): boolean {
  try {
    const url = new URL(withScheme(value));
    const host = url.hostname.replace(/^(www|m|web)\./, "");
    return FACEBOOK_HOSTS.includes(host) && url.pathname.replace(/\//g, "") !== "";
  } catch {
    return false;
  }
}

const OWN_CHECKS: Record<string, (value: string) => FieldError | null> = {
  phone: (value) => (isPhone(value) ? null : { code: "invalid_phone" }),
  whatsapp: (value) => (isPhone(value) ? null : { code: "invalid_phone" }),
  facebook: (value) => (isFacebookPage(value) ? null : { code: "invalid_facebook" }),
};

/** One field's error, as the API checks it; `values` holds its group's answers (WhatsApp beside its phone). */
export function fieldError(field: FieldDef, values: Values): FieldError | null {
  // On the phone's number, WhatsApp is checked as the phone.
  if (field.name === WHATSAPP_FIELD.name && whatsappIsPhone(values)) return null;
  const value = (values[field.name] ?? "").trim();
  if (!value) return isRequired(field, values) ? { code: "required" } : null;
  return checkField(field, value) ?? OWN_CHECKS[field.name]?.(value) ?? null;
}

/** Every confirmation must be ticked to accept. */
export function consentErrors(ticked: ReadonlySet<string>, consentKeys: readonly string[]): Errors {
  const missing = consentKeys.filter((key) => !ticked.has(key));
  return Object.fromEntries(missing.map((key) => [consentErrorKey(key), { code: "consent_required" }]));
}

/** Errors for the shown fields and the confirmations (every one must be ticked to accept). */
export function validateAgreement(
  kind: Kind,
  values: Values,
  ticked: ReadonlySet<string>,
  consentKeys: readonly string[],
): Errors {
  const errors: Errors = {};
  for (const field of allFields(kind)) {
    if (!isShown(kind, field, values)) continue;
    const error = fieldError(field, values);
    if (error) errors[field.name] = error;
  }
  return accepting(values) ? { ...errors, ...consentErrors(ticked, consentKeys) } : errors;
}

/** Before the first save, only the fields the user has left show their errors (live from then on). */
export function touchedErrors(errors: Errors, touched: ReadonlySet<string>): Errors {
  return Object.fromEntries(Object.entries(errors).filter(([name]) => touched.has(name)));
}

const CODE = /^[a-z0-9]{6,32}$/;
const PAGE_PATH = /^\/actualizare-(?:radio|producator)\/[^/]+\/([^/]+)\/?$/;

/** The secret code from /actualizare-radio/<slug>/<code>/, or ?cod=<code> where there are no rules (astro dev). */
export function codeFromLocation(pathname: string, search: string): string | null {
  const code = pathname.match(PAGE_PATH)?.[1] ?? new URLSearchParams(search).get("cod");
  return code && CODE.test(code) ? code : null;
}

/** A random id for this open page, sent with every answer from it: the answer's browser session. */
export function newSessionId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return Array.from({ length: 4 }, () => Math.random().toString(36).slice(2, 10)).join("-");
}
