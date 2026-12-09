import { STATION_AGREEMENT_API_BASE } from "@/constants/constants";
import { captureException } from "@/utils/posthog";

export interface AgreementConsent {
  key: string;
  /** Exactly what the station ticks; stored word for word with its answer. */
  text: string;
}

/** GET /api/v1/station-agreements/<code>/ (backend services/station_agreements.page_data). */
export interface AgreementPage {
  status: "not_sent" | "sent" | "opened" | "accepted" | "declined";
  station: { title: string; slug: string; thumbnail_url: string; website: string };
  values: Record<string, string>;
  answer: { decision: "accept" | "decline"; at: string; terms_version: string } | null;
  /** Every platform key, in order; `selected`: allowed last time, else all. */
  platforms: { options: string[]; selected: string[] };
  consents: AgreementConsent[];
  terms: { version: string; url: string; privacy_url: string; operator: string; contact_email: string };
}

type Failure = "not_found" | "rate_limited" | "network" | "server";
export type LoadResult = { status: "ok"; page: AgreementPage } | { status: Failure };
export type AnswerResult =
  | { status: "ok"; page: AgreementPage }
  | { status: "invalid"; errors: Record<string, string> }
  | { status: Failure | "too_large" };

const agreementUrl = (code: string) => `${STATION_AGREEMENT_API_BASE}${encodeURIComponent(code)}/`;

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
  const status = failure(response.status);
  if (status === "server") captureException(new Error(`HTTP ${response.status}`), "Station agreement load error");
  return { status: status === "too_large" ? "server" : status };
}

/**
 * Sends the answer as form fields (`platforms` and `consents` once per ticked key). No custom
 * headers, so the browser makes a simple CORS request without a preflight.
 */
export async function answerAgreement(
  code: string,
  fields: Record<string, string>,
  choices: { platforms: readonly string[]; consents: readonly string[] },
): Promise<AnswerResult> {
  const body = new URLSearchParams(fields);
  for (const key of choices.platforms) body.append("platforms", key);
  for (const key of choices.consents) body.append("consents", key);
  let response: Response;
  try {
    response = await fetch(agreementUrl(code), { method: "POST", body });
  } catch (error) {
    captureException(error, "Station agreement network error");
    return { status: "network" };
  }
  if (response.ok) return { status: "ok", page: (await readJson(response)) as unknown as AgreementPage };
  if (response.status === 400) {
    const errors = (await readJson(response)).errors;
    return { status: "invalid", errors: errors && typeof errors === "object" ? (errors as Record<string, string>) : {} };
  }
  const status = failure(response.status);
  if (status === "server") captureException(new Error(`HTTP ${response.status}`), "Station agreement server error");
  return { status };
}
