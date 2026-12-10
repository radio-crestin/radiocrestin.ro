/* Page changes that feel fast (README.md "Navigation and motion").
 * - A sidebar item's sub-items open when it is clicked and follow the
 *   current page after a boosted swap.
 * - Boosted navigation (the sidebar's links to boost-safe pages): the page
 *   changes as designed (view transition of the content only:
 *   page-out 70 ms ease-in, page-in 130 ms ease-out; nothing else moves);
 *   afterwards the sidebar marks the new page, the phone
 *   drawer closes, focus moves to the page (screen readers hear it) and it
 *   starts at the top. Unfold's own filter-form set-up runs again.
 * - Two quick clicks: both pages load, only the newest is swapped in. The
 *   check sits on the content the request was for (htmx asks there): once
 *   another page replaced that content its events no longer reach the
 *   document; the newest answer then goes into the content shown now. Back
 *   and Forward drop a boosted answer still under way.
 * - A boosted request that fails (403, 404, 500) loads the page fully: our
 *   error pages are full pages with a way back.
 * - Back and Forward fetch only the page's content again (no history cache,
 *   skeleton.html): the sidebar marks that page, focus moves to it and it
 *   starts at the top; a page that can't be swapped in, or a redirect,
 *   answers 409 (htmx.py) and the page loads fully.
 * Full page loads get a cross-document view transition (CSS) and are
 * prerendered on hover (speculation rules in skeleton.html). Reduced motion
 * turns all of it into plain changes (base.css). */
import { reducedMotion, refusalNote } from "./common.js";

let boosting = false;
let latest = null; // the newest boosted request: older answers are dropped
function markCurrent() {
  const here = window.location.pathname;
  let best = null;
  document.querySelectorAll("#nav-sidebar a.el-nav-item[href]").forEach((link) => {
    const path = new URL(link.href, window.location.href).pathname;
    const matches = path === "/portal/" ? here === path : here.startsWith(path);
    if (matches && (!best || path.length > best.path.length)) best = { link, path };
  });
  document.querySelectorAll("#nav-sidebar a.el-nav-item").forEach((link) => {
    const on = best && link === best.link;
    link.classList.toggle("active", Boolean(on));
    if (on) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  document.querySelectorAll("#nav-sidebar .el-nav-tree").forEach((tree) => {
    openTree(tree, Boolean(tree.querySelector("a.el-nav-item[aria-current=page]")));
  });
}

// A sidebar item's sub-items: open (height and fade, CSS) or closed (inert).
function openTree(tree, open) {
  tree.classList.toggle("open", open);
  tree.querySelector(".el-nav-sub")?.toggleAttribute("inert", !open);
}

// Clicking an item with sub-items opens them at once (the page follows).
function openOnClick(event) {
  const link = event.target.closest("#nav-sidebar .el-nav-tree > a.el-nav-item");
  if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
  openTree(link.parentElement, true);
}

function afterBoost() {
  markCurrent();
  const page = document.getElementById("page");
  if (page && window.Alpine) window.Alpine.$data(page).sideOpen = false;
  const main = document.getElementById("main-content");
  window.scrollTo({ top: 0 });
  main?.focus({ preventScroll: true });
  if (typeof window.filterForm === "function") window.filterForm();
}

export function initMotion() {
  document.addEventListener("click", openOnClick);
  document.addEventListener("htmx:beforeRequest", (event) => {
    if (!event.detail.boosted) return;
    boosting = true;
    const { xhr, target } = event.detail;
    latest = xhr;
    const older = (swap) => {
      if (swap.detail.xhr !== xhr) return;
      target.removeEventListener("htmx:beforeSwap", older);
      if (latest !== xhr) swap.detail.shouldSwap = false;
      else if (!swap.detail.target.isConnected) {
        swap.detail.target = document.getElementById("main-content") ?? swap.detail.target;
      }
    };
    target.addEventListener("htmx:beforeSwap", older);
  });
  document.addEventListener("htmx:afterSettle", (event) => {
    if (!boosting && !event.detail.boosted) return;
    boosting = false;
    afterBoost();
  });
  // A second click while a page change is still fading skips the first view
  // transition; the browser reports that as a rejected promise htmx doesn't
  // handle. It is expected: the newer page wins.
  window.addEventListener("unhandledrejection", (event) => {
    const reason = event.reason;
    if (reason && reason.name === "AbortError" && /transition/i.test(String(reason.message))) event.preventDefault();
  });
  // Back and Forward: a boosted answer still under way is dropped.
  window.addEventListener("popstate", () => {
    latest = null;
  });
  document.addEventListener("htmx:historyRestore", () => {
    latest = null;
    markCurrent();
    window.scrollTo({ top: 0 });
    document.getElementById("main-content")?.focus({ preventScroll: true });
    if (typeof window.filterForm === "function") window.filterForm();
  });
  document.addEventListener("htmx:historyCacheMissLoadError", () => window.location.reload());
  // A refusal or an error the platform answers with its note (too
  // large, too many uploads at once; an action this page sent by
  // itself that was not allowed, is gone, or failed): the note goes into the
  // form that sent it, at the top of its dialog body; the form stays whole
  // (its file chooser, its buttons), never replaced. (A request the code
  // dialog sent again says it in the dialog: reauth.js.)
  // The note is known by the platform's header (errors.py NOTE_HEADER), never
  // by what an answer holds, and only the note's own element goes into the
  // page: whatever else an error answer carries stays out (common.js
  // refusalNote, the one check; reauth.js reads it the same way).
  // A request the page sends while a person types (an add dialog's preview:
  // `data-ui-quiet` on its element) is no action: its failure says nothing.
  // The mark counts on the element that sends, never on what it stands in:
  // an action inside a marked element still says when it fails.
  const quiet = (config) => Boolean(config?.elt?.hasAttribute?.("data-ui-quiet"));
  const ownAction = (config) =>
    config
    && (config.verb || "get").toLowerCase() !== "get"
    && config.triggeringEvent?.type !== "ui-reauth-resend"
    && !quiet(config);
  document.addEventListener("htmx:beforeSwap", (event) => {
    const { xhr, boosted, requestConfig } = event.detail;
    if (boosted || !xhr || xhr.status < 400) return;
    if (requestConfig?.triggeringEvent?.type === "ui-reauth-resend" || quiet(requestConfig)) return;
    const note = refusalNote(xhr);
    if (!note) return;
    event.detail.shouldSwap = false;
    event.detail.isError = false;
    const source = requestConfig?.elt;
    const form = source?.closest?.("form");
    if (!form) {
      refusalToast(note); // a button outside a form: where the page shows its messages
      return;
    }
    let place = form.querySelector("[data-ui-refusal-place]");
    if (!place) {
      place = document.createElement("div");
      place.setAttribute("data-ui-refusal-place", "");
      place.setAttribute("aria-live", "polite");
      (form.querySelector(".el-dialog-body") ?? form).prepend(place);
    }
    place.replaceChildren(document.importNode(note, true)); // (errors/refusal_callout.html, escaped there)
    // A long form (a record page's cards): the note is at its top, so it is
    // brought into view when it is not (its callout says it aloud: role="alert"),
    // also when only the sticky top bar covers it (a dialog lies above the bar).
    const box = place.getBoundingClientRect();
    const bar = form.closest("#modal-content") ? null : document.getElementById("ui-top");
    const covered = Math.max(bar?.getBoundingClientRect().bottom ?? 0, 0);
    if (box.top < covered || box.bottom > window.innerHeight) {
      place.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
    }
  });
  // The note as a toast that stays until closed (ui/shell/toasts.html's region; toasts.js arms it).
  function refusalToast(note) {
    const heading = note.querySelector(".el-note-text b")?.textContent ?? "";
    const said = note.querySelector(".el-note-text span")?.textContent ?? "";
    stayingToast(heading ? `${heading} ${said}` : said, note.querySelector("a[href]"), note.dataset.dismiss);
  }
  function stayingToast(said, link, dismiss) {
    const region = document.getElementById("ui-toasts");
    if (!region || !said) return;
    // (the same words once: a second failure of the same kind adds no second toast)
    for (const shown of region.querySelectorAll("[data-ui-toast-stay] > span")) {
      if (shown.textContent === said) return;
    }
    const toast = document.createElement("div");
    toast.className = "el-toast";
    toast.setAttribute("role", "alert");
    toast.setAttribute("data-ui-toast", "");
    toast.setAttribute("data-ui-toast-stay", "");
    const words = document.createElement("span");
    words.textContent = said;
    toast.append(words);
    if (link) {
      const act = document.createElement("a");
      act.className = "el-toast-act";
      act.href = link.getAttribute("href");
      act.textContent = link.textContent.trim();
      toast.append(act);
    }
    const close = document.createElement("button");
    close.type = "button";
    close.className = "el-toast-x";
    close.setAttribute("data-ui-toast-close", "");
    close.setAttribute("aria-label", dismiss || region.dataset.dismiss || "");
    close.title = dismiss || region.dataset.dismiss || "";
    close.textContent = "×";
    toast.append(close);
    region.append(toast);
  }
  // An action this page sent by itself got an answer without the platform's
  // note (from the edge while the platform restarts), or none at all: said
  // in the region's own words (ui/shell/toasts.html), where the page shows
  // its messages. A part of a page that only loads or polls stays quiet.
  const failedAction = (event) => {
    if (event.detail.boosted) {
      window.location.assign(event.detail.pathInfo.requestPath);
      return;
    }
    if (!ownAction(event.detail.requestConfig)) return;
    stayingToast(document.getElementById("ui-toasts")?.dataset.failed || "");
  };
  document.addEventListener("htmx:responseError", failedAction);
  document.addEventListener("htmx:sendError", failedAction);
}
