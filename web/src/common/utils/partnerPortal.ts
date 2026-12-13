// The update links: the request email's /<slug>/actualizare-date/<code>/, and those mailed before partners worked in
// the admin, /actualizare-radio/<slug>/<code>/ and /actualizare-producator/<slug>/<code>/ (or ?cod=<code>). Partners
// update their details in the admin (admin.radiocrestin.ro/portal/, backend app `partners`), so the Worker sends the
// visitor to the admin's access page, /portal/acces/<code>/, where the code makes the account the first time and opens
// the sign-in page after that; a link without a code opens the sign-in.

/** The admin's address; PUBLIC_PARTNER_PORTAL_URL (build time) points it at a local backend while testing. */
export const PARTNER_PORTAL_URL: string = (
  import.meta.env.PUBLIC_PARTNER_PORTAL_URL || "https://admin.radiocrestin.ro"
).replace(/\/+$/, "");

/** The redirect holds the secret code: never cached, never indexed, never sent on as a referrer. */
export const REDIRECT_HEADERS: Record<string, string> = {
  "Cache-Control": "private, no-store",
  "X-Robots-Tag": "noindex, nofollow",
  "Referrer-Policy": "no-referrer",
};

const CODE = /^[a-z0-9]{6,32}$/;
const PAGE_PATH = /^\/(?:actualizare-(?:radio|producator)\/[^/]+|[^/]+\/actualizare-date)\/([^/]+)\/?$/;

/** The code in a link: after the slug (after actualizare-date), else in ?cod=; null when there is none or it can't be one. */
export function codeFromLocation(pathname: string, search: string): string | null {
  const code = pathname.match(PAGE_PATH)?.[1] ?? new URLSearchParams(search).get("cod");
  return code && CODE.test(code) ? code : null;
}

/** Where a link leads: the code's access page, or the admin (its sign-in) when the link has no code. */
export function portalUrl(url: URL): string {
  const code = codeFromLocation(url.pathname, url.search);
  return code ? `${PARTNER_PORTAL_URL}/portal/acces/${code}/` : `${PARTNER_PORTAL_URL}/portal/`;
}

export function portalRedirect(url: URL): Response {
  return new Response(null, { status: 302, headers: { Location: portalUrl(url), ...REDIRECT_HEADERS } });
}
