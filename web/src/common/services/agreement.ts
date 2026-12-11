import { AGREEMENT_API_BASE } from "@/constants/constants";
import { timeoutSignal } from "@/services/http";

export interface AgreementConsent {
  key: string;
  /** Exactly what the party ticks; stored word for word with its answer. */
  text: string;
}

/** One of an owner's stations (backend/docs/station-owner-agreements.md). */
export interface AgreementStation {
  id: number;
  slug: string;
  title: string;
  thumbnail_url: string;
  /** A new logo sent before and not reviewed yet (agreementArtworkUrl(code, "pending", id)). */
  artwork?: { pending: boolean };
  /** Its public details; public_email, phone and whatsapp are its own ("" = it uses the owner's). */
  values: Record<string, string>;
  /** The last answer asked to take it out of Radio Creștin (its card starts removed). */
  remove?: boolean;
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
  /** A station agreement's owner, its stations and how many it may add: absent from an older API. */
  owner?: { name: string; values: Record<string, string> };
  stations?: AgreementStation[];
  max_new_stations?: number;
}

type Failure = "not_found" | "rate_limited" | "network" | "server";
export type LoadResult = { status: "ok"; page: AgreementPage } | { status: Failure };
export type AnswerResult =
  | { status: "ok"; page: AgreementPage }
  | { status: "invalid"; errors: Record<string, string> }
  | { status: Failure | "too_large" };

const agreementUrl = (code: string) => `${AGREEMENT_API_BASE}${encodeURIComponent(code)}/`;

/** The logo the apps show now, or the new one sent before: served with CORS, so the editor can draw it.
 * Without a station, the primary station's (or a producer's picture). */
export const agreementArtworkUrl = (code: string, which: "current" | "pending", station?: number) =>
  `${agreementUrl(code)}artwork/?v=${which}${station === undefined ? "" : `&station=${station}`}`;

/** A file the answer sends: a logo from the editor, or a new station's logo. */
export interface AnswerFile {
  name: string;
  file: Blob;
  filename: string;
}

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

async function toLoadResult(response: Response): Promise<LoadResult> {
  if (response.ok) return { status: "ok", page: (await readJson(response)) as unknown as AgreementPage };
  // No error reporting here: the page's URL and the API's carry the secret code.
  const status = failure(response.status);
  return { status: status === "too_large" ? "server" : status };
}

/** In the browser: "Încercați din nou" after a failed load. */
export async function loadAgreement(code: string): Promise<LoadResult> {
  let response: Response;
  try {
    response = await fetch(agreementUrl(code), { cache: "no-store" });
  } catch {
    return { status: "network" };
  }
  return toLoadResult(response);
}

export interface ServerLoadOptions {
  /** The Worker's secret AGREEMENT_PROXY_KEY; without it no proxy headers are sent. */
  proxyKey?: string;
  /** The visitor's IP (CF-Connecting-IP), for the API's rate limits. */
  clientIp?: string | null;
  timeoutMs?: number;
}

export const SERVER_LOAD_TIMEOUT_MS = 5000;

/**
 * On the Worker, while it renders the page: every request comes from Cloudflare's addresses, so it says whose
 * request it is (backend/docs/station-owner-agreements.md, "Server-side rendering").
 */
export async function loadAgreementOnServer(
  code: string,
  { proxyKey, clientIp, timeoutMs = SERVER_LOAD_TIMEOUT_MS }: ServerLoadOptions = {},
): Promise<LoadResult> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (proxyKey) {
    headers["X-Agreement-Proxy-Key"] = proxyKey;
    if (clientIp) headers["X-Agreement-Client-IP"] = clientIp;
  }
  let response: Response;
  try {
    response = await fetch(agreementUrl(code), { headers, signal: timeoutSignal(timeoutMs) });
  } catch {
    return { status: "network" };
  }
  return toLoadResult(response);
}

/**
 * Sends the answer as multipart form fields (`consents` once per ticked key; `session_id`, this open page's
 * random id; files: a new logo, a new station's logo). No custom headers, so the browser makes a simple CORS
 * request without a preflight.
 */
export async function answerAgreement(
  code: string,
  fields: Record<string, string>,
  consents: readonly string[],
  sessionId: string,
  files: readonly AnswerFile[] = [],
): Promise<AnswerResult> {
  const body = new FormData();
  for (const [name, value] of Object.entries({ ...fields, session_id: sessionId })) body.append(name, value);
  for (const key of consents) body.append("consents", key);
  for (const { name, file, filename } of files) body.append(name, file, filename);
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
