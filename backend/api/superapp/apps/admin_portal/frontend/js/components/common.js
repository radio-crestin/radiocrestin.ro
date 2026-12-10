/* What several components share, in one place.
 *   FIELD              a form's fields a person types in or picks from
 *   reducedMotion()    the system asks for less motion, or the person did (Settings)
 *   openModal() / closeModal() / modalOpen()   Unfold's modal (the page's own Alpine data)
 *   replaceAddress(edit, region)  the page's address without ?flash= (and
 *                      whatever `edit` changes); a live region reloads from it
 *   refusalNote(xhr)   the platform's note in an answer (errors/refusal_callout.html),
 *                      known by its header (errors.py NOTE_HEADER) only, or null */
export const FIELD = "input:not([type=hidden]), select, textarea";

export function refusalNote(xhr) {
  if (xhr?.getResponseHeader("X-UI-Refusal") !== "1") return null;
  return new DOMParser().parseFromString(xhr.responseText || "", "text/html").querySelector("[data-ui-refusal]");
}

export function reducedMotion() {
  return (
    window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
    document.documentElement.dataset.motion === "reduced"
  );
}

function rootData() {
  return window.Alpine?.$data?.(document.documentElement);
}

export function openModal() {
  const root = rootData();
  if (root && "openModal" in root) root.openModal = true;
}

export function closeModal() {
  const root = rootData();
  if (root && "openModal" in root) root.openModal = false;
}

export function modalOpen() {
  return Boolean(rootData()?.openModal);
}

export function replaceAddress(edit, region) {
  const url = new URL(window.location.href);
  url.searchParams.delete("flash");
  if (edit) edit(url);
  window.history.replaceState(window.history.state, "", url);
  region?.setAttribute("hx-get", url.pathname + url.search);
  return url;
}
