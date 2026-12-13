/* The shell's behaviour (admin/base.html, admin/nav_sidebar.html, unfold/helpers/header.html;
 * themes/dashboard/DESIGN_SYSTEM.md §7).
 *
 *   elShell        on #page: the phone's sidebar drawer (sideOpen: the scrim, Esc, focus kept in it, the page
 *                  behind inert and still) and the rail (a 64 px sidebar of icons): toggleRail(), from the handle
 *                  on the sidebar's edge (aria-expanded: the full sidebar) or the "["
 *                  key; the choice is a cookie (ui_sidebar=rail or full) the server reads (ui_rail, which falls
 *                  back on UNFOLD["SIDEBAR"]["rail"]), so the next page paints at once in it. The column slides
 *                  to its new width (shell.css) and the page lays itself out again under it, clipped sideways
 *                  meanwhile (.is-resizing); once it settles, a window "resize" redraws what sizes itself from
 *                  it (ApexCharts, Chart.js).
 *   elSideNav      the sidebar's links: they keep their scroll position from page to page (sessionStorage) and
 *                  fade at the edge where more are hidden; the accordions stay as the person left them, the
 *                  current page's always open: the groups open on screen are a cookie (ui_nav_open) the server
 *                  reads, so the next page draws them open at once, never closing and opening them again.
 *   elCreateMenu   the top bar's Create menu: marks the entry of the page's own create action (N) on opening.
 *   elSetupGuide   the floating setup guide: expanded, collapsed or closed, kept per guide (localStorage).
 *   initShell()    the keys ("/" search, "[" the rail, "N" the page's create action, "?" the shortcuts
 *                  drawer, "g" then a key: a sidebar page, "c" then a key: a Create menu entry; never while
 *                  typing or under a dialog; with the drawer's switch off only "?" works),
 *                  the accordions' chevrons, the top bar's hairline once the page scrolls, ⌘ on a Mac, the
 *                  settings gear's aria-current after a boosted page change.
 */
import { openContainer } from "./containers.js";
import { lockScroll, unlockScroll } from "./drawer.js";
import { hideTip } from "./tooltip.js";

const SCROLL_KEY = "ui-side-scroll";
const OPEN_TREES_COOKIE = "ui_nav_open"; // sites.py NAV_OPEN_COOKIE
const GUIDE_KEY = "ui-guide:";
const RAIL_COOKIE = "ui_sidebar";
const PHONE = "(max-width: 899.98px)";
// The page's create action, which "N" runs: data-hotkey="n", or the list's primary action (ui/admin.py).
const CREATE_ACTION = '[data-hotkey="n"], [data-ui-primary]';
const CHORD_MS = 1500; // how long "g" or "c" waits for its second key
// The single keys the shortcuts drawer's switch turns off (other scripts' too: list.js's "/" and "N", Unfold's "f").
const SINGLE_KEYS = new Set(["/", "[", "n", "N", "g", "c", "f"]);

function stored(storage, key, fallback) {
  try {
    return storage.getItem(key) ?? fallback;
  } catch (error) {
    return fallback; // private mode: nothing kept
  }
}

function store(storage, key, value) {
  try {
    storage.setItem(key, value);
  } catch (error) {
    /* not kept */
  }
}

function phone() {
  return window.matchMedia(PHONE).matches;
}

// --- The rail ---------------------------------------------------------------------------------------------------

function writeCookie(name, value) {
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  const life = value ? "max-age=31536000" : "max-age=0";
  document.cookie = `${name}=${value}; ${life}; path=/; SameSite=Lax${secure}`;
}

function writeRailCookie(rail) {
  writeCookie(RAIL_COOKIE, rail ? "rail" : "full");
}

const RESIZE_FALLBACK_MS = 400; // longer than the column's slide (--dur-4): when no transitionend comes

/* Once the sidebar's column has its new width, what sizes itself from the window redraws at the page's new width
 * (ApexCharts and Chart.js listen for its resize). A toggle during the slide restarts the wait. */
function afterResize(page) {
  page.uiResizeStop?.();
  let timer = 0;
  const onEnd = (event) => {
    if (event.target === page && event.propertyName === "grid-template-columns") done();
  };
  const stop = () => {
    clearTimeout(timer);
    page.removeEventListener("transitionend", onEnd);
    page.uiResizeStop = null;
  };
  const done = () => {
    stop();
    page.classList.remove("is-resizing");
    window.dispatchEvent(new Event("resize"));
  };
  page.addEventListener("transitionend", onEnd);
  timer = setTimeout(done, RESIZE_FALLBACK_MS);
  page.uiResizeStop = stop;
}

export function setRail(rail) {
  const page = document.getElementById("page");
  if (!page || page.classList.contains("el-rail") === rail) return;
  page.classList.add("is-resizing");
  page.classList.toggle("el-rail", rail);
  afterResize(page);
  writeRailCookie(rail);
  const handle = page.querySelector(".el-rail-handle");
  if (handle) {
    handle.setAttribute("aria-expanded", String(!rail));
    handle.dataset.tip = rail ? handle.dataset.labelRail : handle.dataset.labelFull;
  }
  hideTip();
}

function toggleRail() {
  if (phone()) return;
  setRail(!document.getElementById("page")?.classList.contains("el-rail"));
}

// --- The phone's drawer and the rail toggle (elShell) ------------------------------------------------------------

export function shell() {
  return {
    sideOpen: false,
    init() {
      window.matchMedia(PHONE).addEventListener("change", () => this.closeSide());
    },
    openSide() {
      if (this.sideOpen) return;
      this.sideOpen = true;
      lockScroll();
      document.getElementById("main")?.setAttribute("inert", "");
      this.$nextTick(() => {
        const side = document.getElementById("nav-sidebar");
        const target = side?.querySelector("[aria-current='page']") || side?.querySelector("a[href], button");
        target?.focus({ preventScroll: true });
      });
    },
    closeSide() {
      if (!this.sideOpen) return;
      this.sideOpen = false;
      unlockScroll();
      document.getElementById("main")?.removeAttribute("inert");
      const side = document.getElementById("nav-sidebar");
      if (!side?.contains(document.activeElement)) return;
      document.querySelector(".el-menu-btn")?.focus({ preventScroll: true });
    },
    toggleRail() {
      toggleRail();
    },
  };
}

// --- The sidebar's links and accordions (elSideNav) --------------------------------------------------------------

function keptTrees() {
  const kept = document.cookie.split("; ").find((part) => part.startsWith(`${OPEN_TREES_COOKIE}=`));
  return new Set(kept ? kept.slice(OPEN_TREES_COOKIE.length + 1).split(".") : []);
}

// The groups open on screen, for the server (sites.py _open_groups): the next page draws them open.
export function rememberTrees() {
  const open = [...document.querySelectorAll("#nav-sidebar .el-nav-tree.open[data-tree]")];
  writeCookie(OPEN_TREES_COOKIE, open.map((tree) => tree.dataset.tree).join("."));
}

export function setTree(tree, open) {
  tree.classList.toggle("open", open);
  tree.querySelector(".el-nav-sub")?.toggleAttribute("inert", !open);
  tree.querySelectorAll("[data-nav-toggle]").forEach((button) => button.setAttribute("aria-expanded", String(open)));
}

// Opened or closed at once, without the height animation: a page change shows the sidebar as it is, never moving.
export function showTree(tree, open) {
  if (tree.classList.contains("open") === open) return;
  const nav = tree.closest(".el-side-nav");
  nav?.classList.add("el-no-anim");
  setTree(tree, open);
  requestAnimationFrame(() => requestAnimationFrame(() => nav?.classList.remove("el-no-anim")));
}

export function sideNav() {
  return {
    init() {
      const top = Number(stored(sessionStorage, SCROLL_KEY, 0));
      if (top) this.$el.scrollTop = top;
      // The server drew the groups from the cookie; a page prerendered before the person last opened or closed
      // one is put as they left it, and the current page's group is kept open from now on.
      const kept = keptTrees();
      this.$el.querySelectorAll(".el-nav-tree[data-tree]").forEach((tree) => {
        showTree(tree, tree.classList.contains("current") || kept.has(tree.dataset.tree));
      });
      rememberTrees();
      this.edges();
    },
    remember() {
      store(sessionStorage, SCROLL_KEY, String(this.$el.scrollTop));
      this.edges();
    },
    edges() {
      const el = this.$el;
      el.classList.toggle("more-above", el.scrollTop > 2);
      el.classList.toggle("more-below", el.scrollTop + el.clientHeight < el.scrollHeight - 2);
    },
  };
}

// A chevron (or a parent without a page of its own) opens and closes its sub-items; in the rail, the sidebar
// opens first so they can show.
function onTreeToggle(event) {
  const button = event.target.closest?.("#nav-sidebar [data-nav-toggle]");
  if (!button) return;
  const tree = button.closest(".el-nav-tree");
  if (!tree) return;
  event.preventDefault();
  const page = document.getElementById("page");
  if (page?.classList.contains("el-rail") && !phone()) {
    setRail(false);
    setTree(tree, true);
  } else {
    setTree(tree, !tree.classList.contains("open"));
  }
  rememberTrees();
  const nav = tree.closest(".el-side-nav");
  if (nav) window.setTimeout(() => window.Alpine?.$data(nav)?.edges?.(), 200);
}

// --- The Create menu (elCreateMenu) ------------------------------------------------------------------------------

export function createMenu(base) {
  return {
    ...base,
    toggle() {
      this.markHotkey();
      base.toggle.call(this);
    },
    openAndFocus() {
      this.markHotkey();
      base.openAndFocus.call(this);
    },
    // The entry that is this page's create action (CREATE_ACTION) shows the key.
    markHotkey() {
      const action = [...document.querySelectorAll(CREATE_ACTION)].find((el) => el.hasAttribute("href"));
      const path = action ? new URL(action.href, window.location.href).pathname : "";
      this.$refs.pop?.querySelectorAll("a.el-pop-opt").forEach((link) => {
        link.classList.toggle("has-hotkey", Boolean(path) && new URL(link.href).pathname === path);
      });
    },
    searchAll() {
      this.close();
      window.dispatchEvent(new CustomEvent("opencommand"));
    },
  };
}

// --- The setup guide (elSetupGuide) ------------------------------------------------------------------------------

export function setupGuide() {
  return {
    expanded: false,
    closed: false,
    init() {
      const state = stored(localStorage, this.key(), "");
      this.closed = state === "closed";
      this.expanded = state === "open";
    },
    key() {
      return GUIDE_KEY + (this.$el.dataset.guide || "setup");
    },
    toggle() {
      this.expanded = !this.expanded;
      store(localStorage, this.key(), this.expanded ? "open" : "collapsed");
    },
    close() {
      this.closed = true;
      store(localStorage, this.key(), "closed");
    },
  };
}

// --- Keys --------------------------------------------------------------------------------------------------------

function typing(element) {
  return Boolean(element?.closest?.("input, textarea, select, [contenteditable]:not([contenteditable='false'])"));
}

function layerOpen() {
  if (document.documentElement.classList.contains("el-overlay")) return true;
  return [...document.querySelectorAll("[aria-modal='true'], dialog[open]")].some((el) => el.checkVisibility());
}

function visible(element) {
  return element && !element.disabled && element.checkVisibility();
}

// The person's switch (their saved preference: #ui-keys, unfold/helpers/shortcuts.html); on without the map.
function shortcutsOn() {
  return document.getElementById("ui-keys")?.dataset.enabled !== "off";
}

// The drawer's switch (#ui-keys-on, saved by its own form) turns the keys on or off at once.
function onSwitch(event) {
  const map = document.getElementById("ui-keys");
  if (event.target.id === "ui-keys-on" && map) map.dataset.enabled = event.target.checked ? "on" : "off";
}

// "?": the shortcuts drawer, in R1's small drawer (a page without the containers).
function openShortcuts() {
  const url = document.getElementById("ui-keys")?.dataset.url;
  if (!url) return false;
  if (document.querySelector("[data-ui-host='drawer']")) openContainer("drawer", url, { size: "sm" });
  else window.location.assign(url);
  return true;
}

function samePath(href, other) {
  return new URL(href, window.location.href).pathname === new URL(other, window.location.href).pathname;
}

// A chord's target: a Create menu entry (clicked: it opens as the menu opens it, in the add drawer) or a page of
// the sidebar (the map's link: the sidebar's own link is clicked, so the page change is the sidebar's).
function runChord(chord) {
  const found = [...document.querySelectorAll("[data-chord]")].find((el) => el.dataset.chord === chord);
  if (!found) return false;
  if (!found.closest("#ui-keys")) {
    found.click();
    return true;
  }
  const link = [...document.querySelectorAll("#nav-sidebar a[href]")].find((a) => samePath(a.href, found.href));
  if (link) link.click();
  else window.location.assign(found.href);
  return true;
}

let chord = "";
let chordTimer = 0;

// With the switch off, the single keys stop here (capture), before any script sees them; "?" still opens the drawer.
function guardWhenOff(event) {
  if (shortcutsOn() || event.metaKey || event.ctrlKey || event.altKey || event.isComposing) return;
  if (!SINGLE_KEYS.has(event.key) || typing(event.target) || typing(document.activeElement)) return;
  chord = "";
  event.stopImmediatePropagation();
}

function onKey(event) {
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || event.isComposing) return;
  if (typing(event.target) || typing(document.activeElement) || layerOpen()) return;
  if (chord) {
    const first = chord;
    chord = "";
    window.clearTimeout(chordTimer);
    if (event.key.length === 1 && runChord(`${first} ${event.key.toLowerCase()}`)) event.preventDefault();
    return;
  }
  if ((event.key === "g" || event.key === "c") && shortcutsOn()) {
    event.preventDefault();
    chord = event.key;
    chordTimer = window.setTimeout(() => { chord = ""; }, CHORD_MS);
    return;
  }
  if (event.key === "[") {
    event.preventDefault();
    toggleRail();
  } else if (event.key === "/") {
    // A list's own search field takes "/" (Unfold focuses #searchbar); elsewhere it opens the palette.
    if (visible(document.getElementById("searchbar"))) return;
    event.preventDefault();
    window.dispatchEvent(new CustomEvent("opencommand"));
  } else if (event.key === "?") {
    // The shortcuts drawer, on every keyboard layout; Unfold's own Shift+? handler (its dialog) never sees it.
    event.preventDefault();
    event.stopImmediatePropagation();
    openShortcuts();
  } else if (event.key === "n" || event.key === "N") {
    const action = [...document.querySelectorAll(CREATE_ACTION)].find(visible);
    if (!action) return;
    event.preventDefault();
    action.click();
  }
}

// --- The top bar's hairline ------------------------------------------------------------------------------------

function watchScroll() {
  let scrolled = null;
  const update = () => {
    const now = window.scrollY > 0;
    if (now === scrolled) return;
    scrolled = now;
    document.getElementById("ui-top")?.classList.toggle("scrolled", now);
  };
  window.addEventListener("scroll", update, { passive: true });
  update();
}

// The search palette's results came in (htmx 2 fires afterSettle on the swapped list, not on the field Unfold's
// searchCommand listens to): the keys move over them, the first is active, the suggestions hide; with the field
// emptied the suggestions come back.
function onPaletteResults(event) {
  if (event.detail.target?.id !== "command-results") return;
  const palette = window.Alpine?.$data(event.detail.target.closest("[x-data]"));
  if (!palette) return;
  const typed = Boolean(document.getElementById("search-input-command")?.value.trim());
  const list = typed ? document.getElementById("command-results-list") : document.getElementById("command-history");
  palette.hasResponse = typed;
  palette.items = list ? list.querySelectorAll("li") : undefined;
  palette.totalItems = palette.items?.length || 0;
  palette.currentIndex = palette.totalItems ? 1 : 0;
  if (!typed) document.getElementById("command-results-note")?.replaceChildren();
}

// The settings gear is in the accent on every settings page; a boosted page change keeps the top bar, so it is
// marked here again.
function markSettings() {
  const gear = document.querySelector(".el-top-settings");
  if (!gear) return;
  const path = new URL(gear.href, window.location.href).pathname;
  if (window.location.pathname.startsWith(path)) gear.setAttribute("aria-current", "page");
  else gear.removeAttribute("aria-current");
}

export function initShell() {
  // On window, after the document's listeners: a key a page's own script took (list.js: "/" and "N" on a
  // list) is left to it (defaultPrevented); this runs before Unfold's own key bindings on <html>.
  window.addEventListener("keydown", guardWhenOff, true);
  window.addEventListener("keydown", onKey);
  document.addEventListener("change", onSwitch);
  document.addEventListener("htmx:afterSettle", markSettings);
  document.addEventListener("htmx:afterSettle", onPaletteResults);
  window.addEventListener("popstate", () => window.setTimeout(markSettings, 0));
  document.addEventListener("click", onTreeToggle);
  document.addEventListener("DOMContentLoaded", () => {
    watchScroll();
    if (/Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)) {
      document.querySelectorAll(".js-mod-key").forEach((el) => {
        el.textContent = "⌘ K";
      });
      document.querySelectorAll(".js-mod").forEach((el) => {
        el.textContent = "⌘";
      });
    }
  });
}
