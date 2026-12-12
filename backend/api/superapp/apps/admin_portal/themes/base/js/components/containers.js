/* Containers (ui/containers.py; themes/dashboard/DESIGN_SYSTEM.md §9 "Drawer and dialog"): the right drawer and the small
 * centred dialog that add, edit, quick-create and confirm open in, over the page (ui/containers/host.html, once per
 * page).
 *
 * Opening, by link:
 *   <a href="<url>" data-ui-drawer>            loads <url> into the drawer (673 px; data-ui-size="sm|md|lg": 385,
 *                                              730, 1119 px)
 *   <a href="<url>" data-ui-dialog>            into the dialog (496 px; data-ui-size="sm|md|lg": 368, 648, 944 px)
 *   <button data-ui-drawer="<url>">            the same from a button (the attribute holds the URL)
 * A click with a modifier key or the middle button opens the link as a page (new tab); without JavaScript the link
 * is a page. data-ui-title names the container while its content loads (else the link's aria-label or text).
 *
 * The fragment request: GET <url> with `X-UI-Container: drawer|dialog`; the answer is the container's body, one
 * element marked data-ui-frame (ui/containers/frame.html: header, body, footer; data-ui-size there wins over the
 * link's). An answer without one is no fragment: the URL opens as a page instead. A form inside posts with htmx
 * into the same container, and its answer says what happens:
 *   200 / 422 (or 400)   the container again (422: the form with its errors; the first one gets the focus)
 *   204 + HX-Trigger ui:saved     closes; the page shows the change: the ids in its detail ({"refresh": [...]}),
 *                                 else the page's [data-ui-refresh] regions, are loaded again (an element that
 *                                 listens for ui:saved itself, hx-trigger="ui:saved from:body", refreshes alone;
 *                                 with neither, the page reloads); the focus goes back to what opened it
 *   204 + HX-Trigger ui:created   closes; what opened it gets a "ui-created" event with the detail ({value,
 *                                 label}: a picker selects the new record, combo.js)
 *   HX-Redirect                   the browser goes there (after create: the new record's page)
 *
 * The drawer is in the address (?drawer=<path>): a reload or a shared link opens it again, Back closes it and
 * Forward opens it again. Dialogs never change the address.
 *
 * Closing: Esc, ×, the scrim and Back ask first while the form has changes ("Your progress will be lost": the
 * leave guard of dirty_form.js in the containers' own dialog, Cancel focused, Exit red); the footer's Cancel
 * ([data-ui-cancel]) discards at once. A dialog sits over the drawer (a quick-create from a picker inside it); the
 * drawer is inert meanwhile. Focus stays inside the top one (Tab goes round), moves in on open (the first field with
 * an error, [data-autofocus], the first field, the primary button) and back to what opened it on close. ⌘↵ / Ctrl+↵
 * presses the footer's primary button ([data-ui-submit]). While a form posts, its fields are disabled and the
 * primary button spins (button.css). A field's error goes as soon as it is edited.
 *
 * Motion (containers.css): the drawer slides in 240 ms ease-out with the scrim fading, out in 200 ms; the dialog
 * fades and scales .95 → 1 in 120 ms, out in 200 ms; nothing moves with reduced motion. On a phone the drawer is a
 * full-screen sheet and the dialog a sheet from the bottom.
 *
 * openContainer(kind, url, options) opens one from a script (combo.js's "+ Add …"). */
import { focusables, lockScroll, tabRing, unlockScroll } from "./drawer.js";
import { confirmLeave, isDirty } from "./dirty_form.js";
import { closeModal, reducedMotion } from "./common.js";

const PARAM = "drawer";
const RELEASE = "ui-dirty-release"; // dirty_form.js: the person chose to leave, the form counts as unchanged
const GUARD = "ui-container-guard";
const OUT_MS = 200; // longer than any closing transition: the fallback when no transitionend comes
const LINKS = "[data-ui-drawer], [data-ui-dialog]";
const FIELDS = "input:not([type=hidden]):not([disabled]):not(.el-combo-src):not(.el-sr), textarea:not([disabled]), select:not([disabled]):not(.el-combo-src), button.el-cb";

const containers = {};
let pendingFocus = null; // what opened a container that closed while the page refreshes: focused once it settles

const isMac = () => /Mac|iPhone|iPad|iPod/.test(navigator.platform || navigator.userAgent);

function words(host) {
  const data = host.dataset;
  return {
    close: data.close || "Close",
    cancel: data.cancel || "Cancel",
    loading: data.loading || "Loading…",
    failed: data.failed || "This didn't load.",
    retry: data.retry || "Try again",
  };
}

function titleOf(link) {
  if (link.dataset.uiTitle) return link.dataset.uiTitle;
  if (link.getAttribute("aria-label")) return link.getAttribute("aria-label");
  const copy = link.cloneNode(true);
  copy.querySelectorAll(".el-kbd, kbd, svg, .el-sr").forEach((el) => el.remove());
  return copy.textContent.trim();
}

/* What opened a container, findable again after the page around it was redrawn. */
function keyOf(el) {
  if (!el) return null;
  return { el, id: el.id, href: el.getAttribute("href") || el.getAttribute("data-ui-drawer") || el.getAttribute("data-ui-dialog") };
}

function find(key) {
  if (!key) return null;
  if (key.el?.isConnected) return key.el;
  if (key.id) return document.getElementById(key.id);
  if (!key.href) return null;
  return [...document.querySelectorAll(LINKS)].find(
    (el) => [el.getAttribute("href"), el.getAttribute("data-ui-drawer"), el.getAttribute("data-ui-dialog")].includes(key.href),
  );
}

function focus(key) {
  const el = find(key);
  if (el && el.checkVisibility()) {
    el.focus({ preventScroll: true });
    return true;
  }
  return false;
}

/* The page's own address, without the drawer. */
function baseUrl(href = window.location.href) {
  const url = new URL(href);
  url.searchParams.delete(PARAM);
  return url;
}

function sameSitePath(raw) {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//")) return "";
  try {
    const url = new URL(raw, window.location.origin);
    return url.origin === window.location.origin ? url.pathname + url.search : "";
  } catch (error) {
    return "";
  }
}

function el(tag, css, text) {
  const node = document.createElement(tag);
  if (css) node.className = css;
  if (text !== undefined) node.textContent = text;
  return node;
}

function closeButton(label) {
  const button = el("button", "el-btn el-btn-ghost el-btn-icon el-btn-sm el-c-x");
  button.type = "button";
  button.dataset.uiDismiss = "";
  button.title = label;
  button.setAttribute("aria-label", label);
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  for (const [k, v] of Object.entries({ width: 16, height: 16, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 1.875, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" })) svg.setAttribute(k, String(v));
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", "M18 6 6 18M6 6l12 12"); // Lucide's x (ui/icons.py)
  svg.append(path);
  button.append(svg);
  return button;
}

class Container {
  constructor(kind, host) {
    this.kind = kind;
    this.host = host;
    this.panel = host.querySelector("[data-ui-panel]");
    this.slot = host.querySelector("[data-ui-slot]");
    this.state = "closed";
    this.opener = null;
    this.url = "";
    this.pushed = false; // the drawer added its own history entry (closing goes back over it)
    this.expectPop = false;
    this.timer = 0;
    host.querySelector("[data-ui-scrim]")?.addEventListener("click", () => this.dismiss());
  }

  get open() {
    return this.state === "open" || this.state === "opening";
  }

  frame() {
    return this.slot.querySelector("[data-ui-frame]");
  }

  form() {
    return this.slot.querySelector("form");
  }

  /* The loading shell: the title, a spinner, Cancel; the fragment replaces it. */
  shell(title) {
    const text = words(this.host);
    const frame = el("div", "el-c el-c-loading");
    frame.dataset.uiFrame = "";
    const head = el("header", "el-c-head");
    const heading = el("h2", "el-c-title", title || text.loading);
    heading.id = `ui-${this.kind}-title`;
    head.append(heading, closeButton(text.close));
    const body = el("div", "el-c-body el-c-wait");
    const spin = el("span", "el-spinner el-c-spin");
    spin.setAttribute("role", "status");
    spin.setAttribute("aria-label", text.loading);
    body.append(spin);
    const foot = el("footer", "el-c-foot");
    const cancel = el("button", "el-btn el-btn-sm", text.cancel);
    cancel.type = "button";
    cancel.dataset.uiCancel = "";
    foot.append(cancel);
    frame.append(head, body, foot);
    return frame;
  }

  failed(retry) {
    const text = words(this.host);
    const frame = this.shell(this.frame()?.querySelector(".el-c-title")?.textContent || "");
    const body = frame.querySelector(".el-c-body");
    body.replaceChildren(el("p", "el-c-failed", text.failed));
    const again = el("button", "el-btn el-btn-sm", text.retry);
    again.type = "button";
    again.addEventListener("click", retry);
    body.append(again);
    this.slot.replaceChildren(frame);
    again.focus({ preventScroll: true });
  }

  size(value) {
    const wanted = ["sm", "md", "lg"].includes(value) ? value : "";
    if (wanted) this.panel.dataset.size = wanted;
    else delete this.panel.dataset.size;
  }

  async load(url, options = {}) {
    if (this.open && isDirty(this.slot) && !(await confirmLeave(this.slot, GUARD))) return;
    this.url = url;
    this.size(options.size);
    this.slot.replaceChildren(this.shell(options.title));
    this.labelled();
    if (!this.open) this.show(options.opener);
    this.panel.focus({ preventScroll: true });
    const request = () => window.htmx.ajax("GET", url, {
      source: this.slot, target: this.slot, swap: "innerHTML", headers: { "X-UI-Container": this.kind },
    });
    this.retry = () => {
      this.slot.replaceChildren(this.shell(options.title));
      request();
    };
    request();
  }

  show(opener) {
    clearTimeout(this.timer);
    this.opener = keyOf(opener && opener !== document.body ? opener : document.activeElement);
    if (!Object.values(containers).some((c) => c.open)) lockScroll();
    this.host.hidden = false;
    this.state = "opening";
    this.host.dataset.state = "opening";
    if (this.kind === "dialog" && containers.drawer?.open) containers.drawer.panel.inert = true;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (this.state !== "opening") return;
      this.state = "open";
      this.host.dataset.state = "open";
    }));
  }

  labelled() {
    const heading = this.slot.querySelector(".el-c-title, h2");
    if (!heading) return;
    heading.id ||= `ui-${this.kind}-title`;
    this.panel.setAttribute("aria-labelledby", heading.id);
  }

  /* The fragment is in: its size, its title, the focus, the shortcut's words, the footer's divider. */
  settled() {
    const frame = this.frame();
    if (!frame) return;
    startAutocompletes(frame);
    if (frame.dataset.uiSize !== undefined) this.size(frame.dataset.uiSize);
    this.labelled();
    if (!isMac()) frame.querySelectorAll("[data-ui-mod-enter]").forEach((kbd) => { kbd.textContent = "Ctrl ↵"; });
    this.overflow();
    if (this.panel.contains(document.activeElement) && document.activeElement !== this.panel
        && !document.activeElement.matches("[data-ui-cancel], [data-ui-dismiss]")) return;
    this.focusIn();
  }

  focusIn() {
    const frame = this.frame();
    if (!frame) return;
    const visible = (node) => node && node.checkVisibility();
    const error = [...frame.querySelectorAll(`[aria-invalid="true"], .el-field-bad :is(${FIELDS})`)].find(visible);
    if (error) {
      error.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
      error.focus({ preventScroll: true });
      return;
    }
    const marked = frame.querySelector("[data-autofocus]");
    const field = [...frame.querySelectorAll(`.el-c-body :is(${FIELDS})`)].find(visible);
    const target = visible(marked) ? marked : field || frame.querySelector("[data-ui-submit]") || focusables(this.panel)[0];
    (target || this.panel).focus({ preventScroll: true });
  }

  overflow() {
    const frame = this.frame();
    const body = frame?.querySelector(".el-c-body");
    if (!body) return;
    frame.toggleAttribute("data-overflow", body.scrollTop + body.clientHeight < body.scrollHeight - 1);
  }

  /* Esc, ×, the scrim, Back: asks first while the form has changes. */
  async dismiss() {
    if (!this.open || this.slot.querySelector(".htmx-request")) return;
    if (isDirty(this.slot) && !(await confirmLeave(this.slot, GUARD))) return;
    this.close();
  }

  close({ refocus = true, history = true } = {}) {
    if (!this.open) return;
    this.state = "closing";
    this.host.dataset.state = "closing";
    if (this.kind === "dialog" && containers.drawer) containers.drawer.panel.inert = false;
    if (this.kind === "drawer" && history) this.leaveHistory();
    const done = () => {
      if (this.state !== "closing") return;
      this.state = "closed";
      this.host.hidden = true;
      delete this.host.dataset.state;
      this.slot.replaceChildren();
      this.url = "";
      if (!Object.values(containers).some((c) => c.open)) unlockScroll();
    };
    if (reducedMotion()) done();
    else {
      this.panel.addEventListener("transitionend", done, { once: true });
      this.timer = setTimeout(done, OUT_MS + 60);
    }
    const back = this.opener;
    this.opener = null;
    if (refocus) {
      const top = this.kind === "dialog" && containers.drawer?.open ? containers.drawer : null;
      if (!focus(back) && top) top.focusIn();
    }
    return back;
  }

  /* The drawer's address entry: Back over the one it added, else the address without it. */
  leaveHistory() {
    if (this.pushed) {
      this.pushed = false;
      this.expectPop = true;
      window.history.back();
    } else if (new URL(window.location.href).searchParams.has(PARAM)) {
      window.history.replaceState(window.history.state, "", baseUrl());
    }
  }

  enterHistory(url, push) {
    if (this.kind !== "drawer") return;
    const next = new URL(window.location.href);
    next.searchParams.set(PARAM, url);
    if (push && !this.pushed) {
      window.history.pushState({ uiDrawer: url }, "", next);
      this.pushed = true;
    } else {
      window.history.replaceState({ ...(window.history.state || {}), uiDrawer: url }, "", next);
    }
  }

  saved(detail) {
    const form = this.form();
    if (form) window.dispatchEvent(new CustomEvent(RELEASE, { detail: form }));
    const back = this.close({ refocus: false });
    pendingFocus = back;
    refreshPage(detail?.refresh);
    focus(back);
  }

  created(detail) {
    const back = this.close();
    find(back)?.dispatchEvent(new CustomEvent("ui-created", { bubbles: true, detail }));
  }
}

/* Django's autocompletes in a container's form (radiocrestin.ro, for upstream; ui/containers.py is_autocomplete):
 * the frame lists their scripts and stylesheets (data-ui-scripts: jQuery, select2, autocomplete.js); each loads once,
 * in order, then the new selects start (autocomplete.js starts those present when it first runs). */
const loaded = new Map(); // url -> Promise
function loadOnce(url, css) {
  if (!loaded.has(url)) {
    loaded.set(url, new Promise((resolve, reject) => {
      const node = css ? Object.assign(document.createElement("link"), { rel: "stylesheet", href: url })
        : Object.assign(document.createElement("script"), { src: url, async: false });
      node.onload = resolve;
      node.onerror = reject;
      document.head.append(node);
    }));
  }
  return loaded.get(url);
}
async function startAutocompletes(frame) {
  let wanted;
  try {
    wanted = JSON.parse(frame.dataset.uiScripts || "{}");
  } catch (error) {
    return;
  }
  if (!wanted.js?.length) return;
  (wanted.css || []).forEach((url) => loadOnce(url, true));
  if (!window.django?.jQuery?.fn?.djangoAdminSelect2) {
    for (const url of wanted.js) await loadOnce(url, false); // in order: jQuery first
  }
  const $ = window.django?.jQuery;
  if (!$?.fn?.djangoAdminSelect2) return;
  $(frame).find(".admin-autocomplete").not("[name*=__prefix__]").not(".select2-hidden-accessible").djangoAdminSelect2();
}

/* What a saved change shows on: the regions named, else the page's [data-ui-refresh] ones, loaded again from the
 * page's own address (each region is a partial of the page: HX-Target picks it, ui/htmx.py; a region without one
 * picks itself out of the whole page: a record page's section after its dialog saved); regions that listen for
 * ui:saved themselves need nothing; a page with neither loads again. */
function refreshPage(ids) {
  const outside = (node) => node && !node.closest("[data-ui-host]");
  let regions = (ids || []).map((id) => document.getElementById(id)).filter(outside);
  if (!regions.length && !(ids || []).length) regions = [...document.querySelectorAll("[data-ui-refresh]")].filter(outside);
  if (!regions.length) {
    if (!document.querySelector('[hx-trigger*="ui:saved"]')) reloadPage();
    return;
  }
  const base = baseUrl();
  for (const region of regions) {
    const select = region.id ? `#${CSS.escape(region.id)}` : undefined;
    window.htmx.ajax("GET", base.pathname + base.search, { source: region, target: region, swap: "outerHTML", select });
  }
}

/* The page loaded again, without the drawer. radiocrestin.ro, for upstream: a drawer that saved left its address
 * entry with history.back(), which lands later (asynchronously); reloading at once loaded the address that still had
 * ?drawer=, and the drawer opened again over the saved page. So: once that Back has landed (or at most RELOAD_WAIT_MS
 * later), the address without the drawer. */
const RELOAD_WAIT_MS = 400;
function reloadPage() {
  let done = false;
  const go = () => {
    if (done) return;
    done = true;
    const base = baseUrl();
    if (base.href === window.location.href) window.location.reload();
    else window.location.replace(base);
  };
  const drawer = containers.drawer;
  if (drawer?.expectPop) {
    drawer.afterPop = go;
    setTimeout(go, RELOAD_WAIT_MS);
  } else go();
}

function containerOf(node) {
  return Object.values(containers).find((c) => c.slot.contains(node)) || null;
}

function top() {
  const { drawer, dialog } = containers;
  if (dialog?.open) return dialog;
  if (drawer?.open) return drawer;
  return null;
}

export function openContainer(kind, url, options = {}) {
  const container = containers[kind];
  if (!container) {
    window.location.assign(url);
    return;
  }
  if (kind === "drawer") {
    closeModal(); // Unfold's modal (a quick look) gives way
    const path = sameSitePath(url);
    if (!path) return;
    container.enterHistory(path, options.push !== false);
  }
  container.load(url, options);
}

function onClick(event) {
  const link = event.target.closest?.(LINKS);
  if (!link || event.defaultPrevented || link.closest("[data-ui-host] template")) return;
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return; // a new tab
  if (link.matches("[disabled], [aria-disabled='true']")) {
    event.preventDefault();
    return;
  }
  const kind = link.hasAttribute("data-ui-dialog") ? "dialog" : "drawer";
  const url = link.getAttribute(`data-ui-${kind}`) || link.getAttribute("href");
  if (!url || !containers[kind]) return;
  event.preventDefault();
  // Before htmx's boost and the leave guard see it: opening a container leaves nothing.
  event.stopImmediatePropagation();
  window.dispatchEvent(new CustomEvent("ui-container-open")); // a menu it was in closes (menu.js)
  openContainer(kind, url, { opener: link, size: link.dataset.uiSize, title: titleOf(link) });
}

function onKey(event) {
  const current = top();
  if (!current || document.querySelector("dialog[open]")) return;
  if (event.key === "Escape" && !event.defaultPrevented) {
    if (event.target.closest?.("#modal-content")) return;
    event.preventDefault();
    current.dismiss();
  } else if (event.key === "Tab") {
    tabRing(current.panel, event);
  } else if (event.key === "Enter" && (event.metaKey || event.ctrlKey) && current.panel.contains(event.target)) {
    const primary = [...current.panel.querySelectorAll(".el-c-foot [data-ui-submit]")].find((b) => b.checkVisibility() && !b.disabled);
    if (primary) {
      event.preventDefault();
      primary.click();
    }
  }
}

/* Focus that lands behind the top container comes back in (a native dialog over it keeps its own). */
function onFocusIn(event) {
  const current = top();
  if (!current || current.panel.contains(event.target)) return;
  if (event.target.closest?.("dialog, #modal-content, .el-toasts, .el-tip, .select2-container")) return; // an autocomplete's list
  current.focusIn();
}

function onPopState(event) {
  const drawer = containers.drawer;
  if (!drawer) return;
  if (drawer.expectPop) {
    drawer.expectPop = false;
    event.stopImmediatePropagation(); // our own Back over the drawer's entry: nothing for htmx to restore
    const after = drawer.afterPop;
    drawer.afterPop = null;
    after?.(); // a reload that waited for it (reloadPage)
    return;
  }
  const wanted = sameSitePath(new URL(window.location.href).searchParams.get(PARAM));
  if (!wanted && !drawer.open) return; // not ours
  event.stopImmediatePropagation();
  if (!wanted) {
    if (isDirty(drawer.slot)) {
      // Back while it has changes: the drawer's address goes back on top, then the question.
      const here = new URL(window.location.href);
      here.searchParams.set(PARAM, drawer.url);
      window.history.pushState({ uiDrawer: drawer.url }, "", here);
      drawer.pushed = true;
      drawer.dismiss();
      return;
    }
    drawer.pushed = false;
    drawer.close({ history: false });
  } else if (wanted !== drawer.url) {
    drawer.pushed = true; // Forward onto a drawer's entry: Back from it is the page's
    drawer.load(wanted, {});
  }
}

function onBeforeSwap(event) {
  const { target, xhr, requestConfig } = event.detail;
  if (target?.id === "main-content") {
    // Another page comes in (boosted navigation): the containers over this one go.
    Object.values(containers).forEach((c) => c.close({ refocus: false, history: false }));
    return;
  }
  const owner = Object.values(containers).find((c) => c.slot === target);
  if (!owner) return;
  if (xhr.status === 422 || xhr.status === 400) {
    event.detail.shouldSwap = true;
    event.detail.isError = false;
    return;
  }
  const loading = (requestConfig?.verb || "get").toLowerCase() === "get";
  if (xhr.status >= 200 && xhr.status < 300 && xhr.status !== 204 && loading && !xhr.responseText.includes("data-ui-frame")) {
    // No container body (a page that doesn't know containers): it opens as a page.
    event.detail.shouldSwap = false;
    window.location.assign(requestConfig.path);
  }
}

function onAfterSettle(event) {
  const container = Object.values(containers).find((c) => c.slot === event.detail.target);
  if (container) {
    container.settled();
    return;
  }
  if (pendingFocus && focus(pendingFocus)) pendingFocus = null;
}

function onFailed(event) {
  const target = event.detail.target;
  const container = Object.values(containers).find((c) => c.slot === target);
  if (!container) return;
  const verb = (event.detail.requestConfig?.verb || "get").toLowerCase();
  if (verb === "get") container.failed(() => container.retry?.());
}

/* While a container's form posts, its fields wait (the values are taken already). */
function busy(event, on) {
  const form = event.target;
  if (!(form instanceof HTMLFormElement) || !containerOf(form)) return;
  form.querySelectorAll("[data-ui-fields]").forEach((set) => { set.disabled = on; });
  form.querySelector("[data-ui-submit]")?.setAttribute("aria-busy", on ? "true" : "false");
}

/* A field's error goes as soon as the field is edited. */
function onEdit(event) {
  if (!containerOf(event.target)) return;
  const field = event.target.closest?.(".el-field-bad");
  if (!field) return;
  field.classList.remove("el-field-bad");
  field.querySelectorAll("[aria-invalid='true']").forEach((node) => node.removeAttribute("aria-invalid"));
  field.querySelectorAll("[data-ui-error]").forEach((node) => { node.hidden = true; });
}

export function initContainers() {
  for (const host of document.querySelectorAll("[data-ui-host]")) {
    containers[host.dataset.uiHost] = new Container(host.dataset.uiHost, host);
  }
  if (!containers.drawer && !containers.dialog) return;
  // Capture, and before the leave guard (dirty_form.js) and htmx's boost: initContainers runs first (index.js).
  document.addEventListener("click", onClick, true);
  window.addEventListener("popstate", onPopState, true);
  document.addEventListener("keydown", onKey);
  document.addEventListener("focusin", onFocusIn);
  document.addEventListener("htmx:beforeSwap", onBeforeSwap);
  document.addEventListener("htmx:afterSettle", onAfterSettle);
  document.addEventListener("htmx:responseError", onFailed);
  document.addEventListener("htmx:sendError", onFailed);
  document.addEventListener("htmx:beforeRequest", (event) => busy(event, true));
  document.addEventListener("htmx:afterRequest", (event) => busy(event, false));
  document.addEventListener("input", onEdit);
  document.addEventListener("change", onEdit);
  document.addEventListener("scroll", (event) => {
    if (event.target.classList?.contains("el-c-body")) containerOf(event.target)?.overflow();
  }, true);
  document.addEventListener("ui:saved", (event) => containerOf(event.target)?.saved(event.detail));
  document.addEventListener("ui:created", (event) => containerOf(event.target)?.created(event.detail));
  document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-ui-cancel], [data-ui-dismiss]");
    const container = button && containerOf(button);
    if (!container) return;
    if (button.hasAttribute("data-ui-cancel")) container.close();
    else container.dismiss();
  });
  // A form whose answer leaves the page (HX-Redirect after create) has nothing left to guard.
  document.addEventListener("htmx:beforeOnLoad", (event) => {
    const form = event.detail.elt?.closest?.("form");
    if (form && containerOf(form) && event.detail.xhr?.getResponseHeader("HX-Redirect")) {
      window.dispatchEvent(new CustomEvent(RELEASE, { detail: form }));
    }
  });
  // A reload or a shared link with ?drawer=: the drawer opens again, once htmx and the page are ready.
  const deep = sameSitePath(new URL(window.location.href).searchParams.get(PARAM));
  if (deep && containers.drawer) {
    const reopen = () => containers.drawer.load(deep, {});
    if (document.readyState === "complete") reopen();
    else document.addEventListener("DOMContentLoaded", reopen, { once: true });
  }
}
