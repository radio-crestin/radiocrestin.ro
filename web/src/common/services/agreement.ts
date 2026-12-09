import { AGREEMENT_API_BASE } from "@/constants/constants";

export interface AgreementConsent {
  key: string;
  /** Exactly what the party ticks; stored word for word with its answer. */
  text: string;
}

/** GET /api/v1/agreements/<code>/ (backend services/agreements.page_data). */
export interface AgreementPage {
  kind: "station" | "producer";
  status: "not_sent" | "sent" | "opened" | "accepted" | "declined";
  subject: { title: string; thumbnail_url: string };
  values: Record<string, string>;
  answer: { decision: "accept" | "decline"; at: string } | null;
  /** A new logo sent before and not reviewed yet (agreementArtworkUrl(code, "pending")). */
  artwork?: { pending: boolean };
  consents: AgreementConsent[];
  terms: { version: string; url: string; privacy_url: string; operator: string; contact_email: string };
}

type Failure = "not_found" | "rate_limited" | "network" | "server";
export type LoadResult = { status: "ok"; page: AgreementPage } | { status: Failure };
export type AnswerResult =
  | { status: "ok"; page: AgreementPage }
  | { status: "invalid"; errors: Record<string, string> }
  | { status: Failure | "too_large" };

const agreementUrl = (code: string) => `${AGREEMENT_API_BASE}${encodeURIComponent(code)}/`;

/** The logo the apps show now, or the new one sent before: served with CORS, so the editor can draw it. */
export const agreementArtworkUrl = (code: string, which: "current" | "pending") =>
  `${agreementUrl(code)}artwork/?v=${which}`;

/** What the answer says about the logo: a new one (a square PNG), keep the one sent before, or nothing. */
export type ArtworkAnswer = { logo: Blob } | { keep: true } | null;

function failure(status: number): Failure | "too_large" {
  if (status === 404) return "not_found";
  if (status === 413) return "too_large";
  if (status === 429) return "rate_limited";
  return "server";
}

async function readJson(response: Response): Promise<Record<string, unknown>> {
  try {
    const body = await response.json();
    return body && typeof body === "object" ? body : {};
  } catch {
    return {};
  }
}

export async function loadAgreement(code: string): Promise<LoadResult> {
  let response: Response;
  try {
    response = await fetch(agreementUrl(code), { cache: "no-store" });
  } catch {
    return { status: "network" };
  }
  if (response.ok) return { status: "ok", page: (await readJson(response)) as unknown as AgreementPage };
  // No error reporting here: the page's URL and the API's carry the secret code.
  const status = failure(response.status);
  return { status: status === "too_large" ? "server" : status };
}

/**
 * Sends the answer as multipart form fields (`consents` once per ticked key; `session_id`, this open page's
 * random id; `artwork`, a new logo, or `artwork_keep`). No custom headers, so the browser makes a simple CORS
 * request without a preflight.
 */
export async function answerAgreement(
  code: string,
  fields: Record<string, string>,
  consents: readonly string[],
  sessionId: string,
  artwork: ArtworkAnswer = null,
): Promise<AnswerResult> {
  const body = new FormData();
  for (const [name, value] of Object.entries({ ...fields, session_id: sessionId })) body.append(name, value);
  for (const key of consents) body.append("consents", key);
  if (artwork && "logo" in artwork) body.append("artwork", artwork.logo, "sigla.png");
  else if (artwork) body.append("artwork_keep", "1");
  let response: Response;
  try {
    response = await fetch(agreementUrl(code), { method: "POST", body });
  } catch {
    return { status: "network" };
  }
  if (response.ok) return { status: "ok", page: (await readJson(response)) as unknown as AgreementPage };
  if (response.status === 400) {
    const errors = (await readJson(response)).errors;
    return { status: "invalid", errors: errors && typeof errors === "object" ? (errors as Record<string, string>) : {} };
  }
  return { status: failure(response.status) };
}
