/* Page changes that feel fast (themes/dashboard/DESIGN_SYSTEM.md §6 "Page change").
 * - A sidebar item's sub-items open when it is clicked, and the group of the
 *   current page opens after a boosted swap (the others stay as the person
 *   left them: shell.js).
 * - Boosted navigation (the sidebar's links to boost-safe pages) looks like a
 *   page load, only faster: the sidebar marks the page at the click; the new
 *   content shows the moment it arrives, already at the top (the scroll is
 *   set before it paints, never animated), fading in over 120 ms as
 *   Stripe's does; when the page's box changed (a list's full width, a
 *   record's centred box: shell.css), the top bar's row fades in with it, so
 *   the search never jumps sideways in sight. Nothing waits for the fade, and
 *   with reduced motion there is none. In the same frame the phone drawer
 *   closes and focus moves to the page (screen readers hear it). Unfold's own
 *   filter-form set-up runs again. Only an answer that
 *   keeps the person waiting over 300 ms shows the skeleton of the page that
 *   comes first (ui/shell/skeletons.html: the link's data-skeleton, else
 *   "page"): a quicker one would only flash it.
 * - Two quick clicks: both pages load, only the newest is swapped in. The
 *   check sits on the content the request was for (htmx asks there): once
 *   another page replaced that content its events no longer reach the
 *   document; the newest answer then goes into the content shown now. Back
 *   and Forward drop a boosted answer still under way.
 * - A pager's Previous and Next (inside data-ui-page-turn: a list's, the
 *   notifications') fetch only the results, yet turn the page as a page load
 *   does: the page is at the top before the new rows paint (or once a list's
 *   skeleton rows show: data_table.js), it fades in as above, focus moves to
 *   it, and Back returns to where the person was.
 * - A boosted request that fails (403, 404, 500) loads the page fully: our
 *   error pages are full pages with a way back.
 * - Back and Forward fetch only the page's content again (no history cache,
 *   skeleton.html): the sidebar marks that page, focus moves to it and it is
 *   scrolled where the person left it, as the browser does for full pages;
 *   a page that can't be swapped in, or a redirect, answers 409 (htmx.py)
 *   and the page loads fully.
 * Full page loads are prerendered on hover (speculation rules in
 * skeleton.html); the browser keeps the old page on screen until the new one
 * paints. */
import { reducedMotion, refusalNote } from "./common.js";
import { rememberTrees, setTree, showTree } from "./shell.js";

const SKELETON_DELAY_MS = 300;
const INSTANT = { top: 0, left: 0, behavior: "instant" };
const FADE_IN = [{ opacity: 0 }, { opacity: 1 }];
const ARRIVING = { duration: 120, easing: "cubic-bezier(0, 0, 0.4, 1)" }; // Stripe's page fade: quick, easing out
let shownBox = null; // "list" or "page": the box of the page on screen (shell.css --page-cap)
let latest = null; // the newest boosted request under way: older answers are dropped
const scrolled = new Map(); // where each page was scrolled to when it was left, by path: Back and Forward return there
const currentPath = () => window.location.pathname + window.location.search;
let shownPath = currentPath();
function leave() {
  scrolled.set(shownPath, window.scrollY);
}
// The sidebar marks the page shown (or `chosen`, the link just clicked: at once, before its page arrives).
function markCurrent(chosen = null) {
  const here = window.location.pathname;
  let best = chosen ? { link: chosen } : null;
  if (!chosen) {
    document.querySelectorAll("#nav-sidebar a.el-nav-item[href]").forEach((link) => {
      const path = new URL(link.href, window.location.href).pathname;
      const matches = path === "/portal/" ? here === path : here.startsWith(path);
      if (matches && (!best || path.length > best.path.length)) best = { link, path };
    });
  }
  document.querySelectorAll("#nav-sidebar a.el-nav-item").forEach((link) => {
    const on = best && link === best.link;
    link.classList.toggle("active", Boolean(on));
    if (on) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  // The current page's group opens at once (never animated in a page change); groups left open stay open.
  document.querySelectorAll("#nav-sidebar .el-nav-tree").forEach((tree) => {
    const current = Boolean(tree.querySelector("a.el-nav-item[aria-current=page]"));
    tree.classList.toggle("current", current);
    if (current) showTree(tree, true);
  });
  rememberTrees();
}

// Clicking an item with sub-items opens them at once (the page follows).
function openOnClick(event) {
  const link = event.target.closest("#nav-sidebar .el-nav-tree a.el-nav-item:not(.el-nav-subitem)");
  if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
  setTree(link.closest(".el-nav-tree"), true);
  rememberTrees();
}

// A list fills the window; every other page sits in a centred box (shell.css reads the same markup), unless the
// person chose Full width for every page.
function boxOf(main) {
  if (document.documentElement.dataset.pageWidth === "full") return "list";
  return main?.querySelector(":scope > .el-page > :is(.el-dt-page, .el-skel-toolbar)") ? "list" : "page";
}

// What just came into the content fades in; the top bar's row too when the page's box changed under it.
function arrive() {
  const main = document.getElementById("main-content");
  if (!main) return;
  const box = boxOf(main);
  const moved = shownBox !== null && box !== shownBox;
  shownBox = box;
  if (reducedMotion()) return;
  main.animate(FADE_IN, ARRIVING);
  if (moved) document.querySelector(".el-top-in")?.animate(FADE_IN, ARRIVING);
}

// The skeleton of the page a boosted link opens, in the content, while its answer is under way.
function showSkeleton(kind) {
  const template = document.getElementById(`ui-skel-${kind}`) || document.getElementById("ui-skel-page");
  const main = document.getElementById("main-content");
  if (!template || !main) return;
  window.scrollTo(INSTANT); // while the old content still lays out: no extra layout
  main.replaceChildren(template.content.cloneNode(true));
  arrive();
}

function skeletonSoon(detail) {
  const link = detail.elt?.closest?.("a[href], [data-skeleton]");
  if (!link || detail.target?.id !== "main-content") return;
  const kind = link.closest("[data-skeleton]")?.dataset.skeleton || "page";
  const { xhr } = detail;
  const timer = window.setTimeout(() => {
    if (latest === xhr) showSkeleton(kind);
  }, SKELETON_DELAY_MS);
  xhr.addEventListener("loadend", () => window.clearTimeout(timer));
}

export function toTop() {
  window.scrollTo(INSTANT);
}

export function turnsPage(detail) {
  return Boolean(detail?.elt?.closest?.("[data-ui-page-turn]"));
}

function initPageTurns() {
  const turns = new WeakSet(); // the requests a pager's link sent, until their answer is in
  let turning = false;
  document.addEventListener("htmx:beforeRequest", (event) => {
    if (!turnsPage(event.detail)) return;
    if (!turning) leave(); // (a second click while one loads: the skeleton may have scrolled already)
    turning = true;
    turns.add(event.detail.xhr);
  });
  document.addEventListener("htmx:beforeSwap", (event) => {
    if (turns.has(event.detail.xhr) && event.detail.shouldSwap) toTop(); // while the old rows still lay out
  });
  // (Sent for every element swapped in, out-of-band ones too: the first one turns the page.)
  document.addEventListener("htmx:afterSwap", (event) => {
    if (!turns.delete(event.detail.xhr)) return;
    turning = false;
    arrive();
    document.getElementById("main-content")?.focus({ preventScroll: true });
  });
  document.addEventListener("htmx:afterRequest", (event) => {
    if (turns.delete(event.detail.xhr)) turning = false; // failed: nothing came in
  });
}

// The new page is in: everything that goes with it happens before it paints.
function shown() {
  latest = null;
  shownPath = currentPath();
  markCurrent();
  arrive();
  const page = document.getElementById("page");
  if (page && window.Alpine) window.Alpine.$data(page)?.closeSide?.();
  document.getElementById("main-content")?.focus({ preventScroll: true });
  if (typeof window.filterForm === "function") window.filterForm();
}

export function initMotion() {
  shownBox = boxOf(document.getElementById("main-content"));
  // The browser's own scroll restoring would run at Back, before the content arrives; we restore after it, and
  // hand full page loads (a reload, another site's Back) back to the browser.
  window.history.scrollRestoration = "manual";
  window.addEventListener("pagehide", () => {
    window.history.scrollRestoration = "auto";
  });
  window.addEventListener("pageshow", () => {
    window.history.scrollRestoration = "manual";
  });
  document.addEventListener("click", openOnClick);
  // A part of the page that changed the address (a search, a filter, a page turn): Back and Forward keep its place.
  const followAddress = () => {
    shownPath = currentPath();
  };
  document.addEventListener("htmx:pushedIntoHistory", followAddress);
  document.addEventListener("htmx:replacedInHistory", followAddress);
  initPageTurns();
  document.addEventListener("htmx:beforeRequest", (event) => {
    if (!event.detail.boosted) return;
    const { xhr, target } = event.detail;
    if (!latest) leave(); // (a second click while one loads: the skeleton may have scrolled already)
    latest = xhr;
    if (event.detail.elt?.matches?.("#nav-sidebar a.el-nav-item")) markCurrent(event.detail.elt);
    skeletonSoon(event.detail);
    const older = (swap) => {
      if (swap.detail.xhr !== xhr) return;
      target.removeEventListener("htmx:beforeSwap", older);
      if (latest !== xhr) swap.detail.shouldSwap = false;
      else if (!swap.detail.target.isConnected) {
        swap.detail.target = document.getElementById("main-content") ?? swap.detail.target;
      }
      // At the top before the new page paints, set while the old one still lays out (no extra layout): like a
      // page load, never a scroll the person sees.
      if (swap.detail.shouldSwap) window.scrollTo(INSTANT);
    };
    target.addEventListener("htmx:beforeSwap", older);
  });
  document.addEventListener("htmx:afterSwap", (event) => {
    if (event.detail.boosted && latest && event.detail.xhr === latest) shown();
  });
  // Back and Forward: a boosted answer still under way is dropped; the page left keeps its place.
  window.addEventListener("popstate", () => {
    if (!latest) leave();
    latest = null;
  });
  document.addEventListener("htmx:historyRestore", () => {
    window.scrollTo({ ...INSTANT, top: scrolled.get(currentPath()) ?? 0 });
    shown();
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
