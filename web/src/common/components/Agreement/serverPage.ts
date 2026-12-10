// The agreement pages render on the Worker (src/pages/actualizare-radio/[...path].astro and the producer's): the
// page's data is in the HTML, and the form starts from it without asking the API again.
import { loadAgreementOnServer, type LoadResult } from "@/services/agreement";
import { codeFromLocation } from "./fields";
import { pageTitle } from "./pageCopy";

/** `public/_headers` covers only the static files: the Worker's responses carry their own. */
export const PAGE_HEADERS: Record<string, string> = {
  // The page holds an owner's details: never cached, by a browser or by Cloudflare.
  "Cache-Control": "private, no-store",
  // Kept out of search engines, and the address (the secret code) is never sent to other sites as a referrer.
  "X-Robots-Tag": "noindex, nofollow",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
};

/** The page's HTTP status for what the API answered: a wrong code is a 404; the API's trouble, a gateway error. */
const HTTP_STATUS: Record<LoadResult["status"], number> = {
  ok: 200,
  not_found: 404,
  rate_limited: 429,
  server: 502,
  network: 504,
};

export interface ServerPage {
  code: string | null;
  initial: LoadResult;
  status: number;
  /** The tab's title, with the party's name; null when there is no page to show. */
  title: string | null;
}

/** Reads the page's data for this request: the code from its URL, the visitor's IP from Cloudflare. */
export async function loadServerPage(url: URL, request: Request, proxyKey?: string): Promise<ServerPage> {
  const code = codeFromLocation(url.pathname, url.search);
  const clientIp = request.headers.get("cf-connecting-ip");
  const initial: LoadResult = code ? await loadAgreementOnServer(code, { proxyKey, clientIp }) : { status: "not_found" };
  return {
    code,
    initial,
    status: HTTP_STATUS[initial.status],
    title: initial.status === "ok" ? pageTitle(initial.page) : null,
  };
}
