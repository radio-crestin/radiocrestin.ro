/* Containers (ui/containers.py; themes/dashboard/DESIGN_SYSTEM.md §9 "Drawer and dialog"): the right drawer and the small
 * centred dialog that add, edit, quick-create and confirm open in, over the page (ui/containers/host.html, once per
 * page).
 *
 * Opening, by link:
 *   <a href="<url>" data-ui-drawer>            loads <url> into the drawer (673 px; data-ui-size="sm|md|lg": 385,
 *                                              730, 1119 px)
 *   <a href="<url>" data-ui-dialog>            into the dialog (496 px; data-ui-size="sm|md|lg": 368, 648, 944 px)
 *   <button data-ui-drawer="<url>">            the same from a button (the attribute holds the URL)
 *   data-ui-open-now="<param>" on such a link  opens it as the page loads (the address's <param> asked for it and
 *                                              leaves the address)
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
 * Forward opens it again. A save that reloads the page takes the drawer out of the address first, at once (Back over
 * its entry would come after the reload), so neither the reload nor a later Back opens it again. Dialogs never change
 * the address.
 *
 * A form whose widgets bring scripts and stylesheets (a frame's <template data-ui-media>: ui/containers.py
 * widget_media) shows once they are in: each loads once per page, the scripts one after the other, before the frame
 * is swapped in (so a script that configures its widgets, Trix's, runs before they appear, as on a page). Then, and
 * after every later swap of such a frame (an answer with errors), a "formset:added" event on its fields lets each
 * widget script set up what is inside event.target: Django's admin sends it for a new inline row, and the admin's
 * widget scripts (select2, Unfold's, ours) listen for it. A script that fails to load leaves its widget plain; the
 * header's "Open as page" ([data-ui-page]) opens the same form as a full page (asking first while it has changes).
 *
 * Closing: Esc, ×, the scrim and Back ask first while the form has changes ("Your progress will be lost": the
 * leave guard of dirty_form.js in the containers' own dialog, Cancel focused, Exit red); the footer's Cancel
 * ([data-ui-cancel]) discards at once. A dialog sits over the drawer (a quick-create from a picker inside it); the
 * drawer is inert meanwhile. A drawer opened from inside the dialog takes the dialog's place. Focus stays inside the top one (Tab goes round), moves in on open (the first field with
 * an error, [data-autofocus], the first field, the primary button) and back to what opened it on close. ⌘↵ / Ctrl+↵
 * presses the footer's primary button ([data-ui-submit]). While a form posts, its fields are disabled and the
 * primary button spins (button.css). A field's error goes as soon as it is edited.
 *
 * Motion (containers.css): the drawer slides in 240 ms ease-out with the scrim fading, out in 200 ms; the dialog
 * fades and scales .95 → 1 in 120 ms, out in 200 ms; nothing moves with reduced motion. On a phone the drawer is a
 * full-screen sheet and the dialog a sheet from the bottom.
 *
 * Loading at its final size: while the fragment loads, the container shows a skeleton of the form, drawn from a list
 * of its parts from the top (ui/containers.py skeleton): "l<n>" the locked strip of n values, "s" a section after
 * another, "h" a section's heading, "d" a closed section, and each row of fields as its height in rows of a plain
 * field ("1": a 20 px label line over a 32 px box, 16 px to the next; "<wide>/<phone>" when a phone draws it taller).
 * The list is the one the same form had last time, else the opener's (data-ui-rows: ui/containers.py opens() and
 * form_rows(), the record page's pencils and Edit, a related list's add), else 4 plain rows (none for a small dialog:
 * a confirmation's lines). A dialog opens at the height the same form last took; a drawer is full height anyway. The
 * form replaces the skeleton in place, and a dialog's change of height (a first open, a form back with its errors)
 * is a 180 ms transition a frame after the swap, once the widgets' scripts set them up; none with reduced motion. A
 * form's shape is remembered when it loads and when it closes untouched, in sessionStorage ("ui-container-shapes", at
 * most SHAPES_KEPT, the oldest go first): its height, parts, width and body only, under the container, the screen's
 * kind (a phone's sheet is another shape) and its address with ids as "*" and only the names of its query
 * (`_fieldset`'s value kept), so every record's "Edit billing information" shares one and nothing typed (a picker's
 * `_quick=`, a list's search) is ever kept.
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
const MEDIA = "template[data-ui-media]";
const SELF_REFRESH = '[hx-trigger*="ui:saved"]'; // a region that loads itself again on ui:saved
const BEHIND = "#page, #ui-editor"; // the page under the containers (admin/base.html, ui/editor/editor.html)
const FIELDS = "input:not([type=hidden]):not([disabled]):not(.el-combo-src):not(.el-sr), textarea:not([disabled]), select:not([disabled]):not(.el-combo-src):not(.select2-hidden-accessible), button.el-cb";

const SHAPES = "ui-container-shapes"; // sessionStorage: shape key -> {h, plan, size, body} (shapeKey)
const SHAPES_KEPT = 60;
const SIZES = ["sm", "md", "lg"];
const PLAIN = ["1", "1", "1", "1"]; // the skeleton when neither an earlier load nor the opener says
const MOST_PARTS = 24; // more never show: the body scrolls
const ROW_PX = 72; // a row of plain fields: a 20 px label line, 4 px, a 32 px box, 16 px to the next (forms.css)
const PART = /^(s|h|d|l\d{1,2}|\d{1,2}(\.\d{1,2})?(\/\d{1,2}(\.\d{1,2})?)?)$/;
const FIT_MS = 180;
const PHONE = "(max-width: 639.98px)"; // containers.css: the sheets
const ID = /^(\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i;
const SHAPING = ["_fieldset"]; // query values that name the form (a section's slug); the rest keep their names only
const UNSHAPING = ["_changelist_filters"]; // query names that never change the form (a list's filters)

const containers = {};
let pendingFocus = null; // what opened a container that closed while the page refreshes: focused once it settles
const media = new Map(); // a widget's script or stylesheet (its absolute URL) -> the promise of it having loaded
const loaded = new Set(); // the URLs whose promise resolved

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

/* --- A form's shape (loading at its final size) ------------------------------------------------------------------ */

/* Where a form's shape is kept: the container, the screen's kind and the address with its ids as "*" and its query's
 * names only (`_fieldset=<slug>` whole): the same form of every record alike, and nothing a person typed. */
function shapeKey(kind, url) {
  const at = new URL(url, window.location.href);
  const screen = window.matchMedia(PHONE).matches ? "phone" : "wide";
  const path = at.pathname.split("/").map((part) => (ID.test(part) ? "*" : part)).join("/");
  const names = [...new Set(at.searchParams.keys())].filter((name) => !UNSHAPING.includes(name)).sort();
  const query = names.map((name) => (SHAPING.includes(name) ? `${name}=${at.searchParams.get(name)}` : name)).join("&");
  return `${kind} ${screen} ${path}${query ? `?${query}` : ""}`;
}

function shapes() {
  try {
    const all = JSON.parse(window.sessionStorage.getItem(SHAPES) || "{}");
    return all && typeof all === "object" && !Array.isArray(all) ? all : {};
  } catch (error) {
    return {};
  }
}

/* The shape the same form last took, its parts checked (the storage is the page's to change). */
function shapeOf(kind, url) {
  const shape = shapes()[shapeKey(kind, url)];
  if (!shape || typeof shape !== "object") return null;
  return {
    h: Number.isFinite(shape.h) && shape.h > 0 ? shape.h : 0,
    plan: planOf(shape.plan),
    size: SIZES.includes(shape.size) ? shape.size : "",
    body: shape.body === "plain" ? "plain" : "sub",
  };
}

function remember(kind, url, shape) {
  try {
    const all = shapes();
    const key = shapeKey(kind, url);
    delete all[key]; // the newest last: the oldest go first
    all[key] = shape;
    const keys = Object.keys(all);
    keys.slice(0, Math.max(0, keys.length - SHAPES_KEPT)).forEach((old) => delete all[old]);
    window.sessionStorage.setItem(SHAPES, JSON.stringify(all));
  } catch (error) {
    // storage full or off: nothing is remembered, the skeleton's own height is used
  }
}

/* A skeleton's list of parts (words, or a list of them: what is kept), its unknown words left out; null for none. */
function planOf(words) {
  const parts = typeof words === "string" ? words.trim().split(/\s+/).filter(Boolean) : words;
  if (!Array.isArray(parts)) return null;
  return parts.filter((part) => typeof part === "string" && PART.test(part)).slice(0, MOST_PARTS);
}

const RECURSE = ".el-c-body, .el-c-fields, .el-c-view, .el-fsec, .el-fsec-fields, details";

/* A form's parts as they show (planOf's words): what the next skeleton of it draws. */
function measuredPlan(frame) {
  const plan = [];
  const rows = (node) => String(Math.round(((node.getBoundingClientRect().height + 16) / ROW_PX) * 100) / 100);
  const walk = (node) => {
    for (const child of node.children) {
      if (plan.length >= MOST_PARTS) return;
      if (!child.checkVisibility() || child.getBoundingClientRect().height < 1) continue;
      if (child.matches(".el-fsec + .el-fsec")) plan.push("s");
      if (child.matches(".el-flocked")) plan.push(`l${Math.min(child.querySelectorAll(".el-flocked-item").length, 99)}`);
      else if (child.matches(".el-fsec-title")) plan.push("h");
      else if (child.matches(".el-fdisc")) plan.push("d");
      else if (child.matches(RECURSE)) walk(child);
      else plan.push(rows(child));
    }
  };
  const body = frame.querySelector(".el-c-body");
  if (body) walk(body);
  return planOf(plan);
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

/* --- A frame's widget media ------------------------------------------------------------------------------------ */

function absolute(url) {
  try {
    const found = new URL(url, window.location.href);
    return found.protocol === "https:" || found.protocol === "http:" ? found.href : "";
  } catch (error) {
    return "";
  }
}

/* Whether the page has it already (its own head, a page's form media), outside the containers. */
function onPage(asset, url) {
  const selector = asset.tagName === "SCRIPT" ? "script[src]" : "link[rel~='stylesheet'][href]";
  return [...document.querySelectorAll(selector)].some(
    (node) => (node.src || node.href) === url && !node.closest("[data-ui-host]"),
  );
}

function assetUrl(asset) {
  return absolute(asset.getAttribute(asset.tagName === "SCRIPT" ? "src" : "href") || "");
}

/* One script or stylesheet, once per page: a copy of the frame's tag in <head>, resolved once it loaded (or failed:
 * the widget stays plain). */
function loadAsset(asset) {
  const url = assetUrl(asset);
  if (!url) return Promise.resolve();
  if (!media.has(url)) {
    if (onPage(asset, url)) {
      loaded.add(url);
      media.set(url, Promise.resolve());
    } else {
      const node = document.createElement(asset.tagName.toLowerCase());
      for (const { name, value } of asset.attributes) node.setAttribute(name, value);
      if (asset.tagName === "SCRIPT") node.async = false;
      media.set(url, new Promise((resolve) => {
        const done = () => {
          loaded.add(url);
          resolve();
        };
        node.addEventListener("load", done, { once: true });
        node.addEventListener("error", () => {
          console.warn(`A widget's file didn't load: ${url}`);
          done();
        }, { once: true });
      }));
      document.head.append(node);
    }
  }
  return media.get(url);
}

function assetsOf(template) {
  return [...template.content.querySelectorAll("script[src], link[rel~='stylesheet'][href]")];
}

/* Whether a frame's media has a file that isn't in yet (never asked for, or still on its way). */
function missing(template) {
  return assetsOf(template).some((asset) => {
    const url = assetUrl(asset);
    return url && !loaded.has(url) && !onPage(asset, url);
  });
}

// Django's jQuery, and jquery.init.js, which takes the global jQuery away into django.jQuery (noConflict).
const JQUERY = /\/admin\/js\/vendor\/jquery\/jquery(\.min)?\.js$/;
const JQUERY_INIT = /\/admin\/js\/jquery\.init\.js$/;

/* A jQuery plugin Django lists between jquery.js and jquery.init.js (select2) finds the global jQuery as it runs, as
 * on Django's pages. When the page has both already, the page's django.jQuery is lent as the global meanwhile, so the
 * plugin lands on the jQuery the admin's scripts use. */
function lendJquery() {
  if (window.jQuery || !window.django?.jQuery) return () => {};
  const lendDollar = !window.$;
  window.jQuery = window.django.jQuery;
  if (lendDollar) window.$ = window.django.jQuery;
  return () => {
    delete window.jQuery;
    if (lendDollar) delete window.$;
  };
}

async function loadMedia(template) {
  const assets = assetsOf(template);
  const styles = assets.filter((asset) => asset.tagName === "LINK").map(loadAsset);
  let giveBack = null;
  for (const script of assets.filter((asset) => asset.tagName === "SCRIPT")) {
    const url = assetUrl(script);
    if (JQUERY_INIT.test(url) && giveBack) {
      giveBack();
      giveBack = null;
    }
    await loadAsset(script);
    if (JQUERY.test(url)) giveBack = lendJquery();
  }
  giveBack?.();
  await Promise.all(styles);
}

function mediaIn(html) {
  if (!html.includes("data-ui-media")) return null;
  return new DOMParser().parseFromString(html, "text/html").querySelector(MEDIA);
}

/* The frame's widgets set themselves up, as in a new inline row of Django's admin (event.target: its fields). */
function setUpWidgets(frame) {
  if (!frame.querySelector(MEDIA)) return;
  const fields = frame.querySelector("[data-ui-fields]") || frame;
  fields.dispatchEvent(new CustomEvent("formset:added", { bubbles: true, detail: { formsetName: "" } }));
}

/* The skeleton's parts (planOf): a field's label line over its box, as tall as its rows; a section's heading, a
 * closed section's line, the locked strip (its own classes: forms.css), a section after another under its divider;
 * with none, a confirmation's two lines of text. */
function skeletonOf(plan) {
  if (!plan.length) {
    const lines = el("div", "el-c-skel-text");
    lines.setAttribute("aria-hidden", "true");
    lines.append(el("span", "el-skel el-skel-line"), el("span", "el-skel el-skel-line"));
    return [lines];
  }
  const phone = window.matchMedia(PHONE).matches;
  const parts = [];
  let after = false; // the next part starts a section after another
  for (const word of plan) {
    if (word === "s") {
      after = true;
      continue;
    }
    let part;
    if (word === "h") part = bar("el-c-skel-head");
    else if (word === "d") part = bar("el-c-skel-disc");
    else if (word[0] === "l") part = lockedStrip(Number(word.slice(1)));
    else {
      const [wide, onPhone] = word.split("/");
      part = skeletonField(Number(phone && onPhone ? onPhone : wide));
    }
    part.classList.toggle("el-c-skel-after", after);
    part.setAttribute("aria-hidden", "true");
    after = false;
    parts.push(part);
  }
  return parts;
}

function bar(css) {
  const part = el("div", css);
  part.append(el("span", "el-skel el-skel-line"));
  return part;
}

function lockedStrip(count) {
  const strip = el("div", "el-flocked el-c-skel-locked");
  const list = el("div", "el-flocked-list");
  for (let i = 0; i < Math.max(count, 1); i += 1) {
    const item = el("div", "el-flocked-item");
    item.append(el("span", "el-skel el-c-skel-dt"), el("span", "el-skel el-c-skel-dd"));
    list.append(item);
  }
  strip.append(list);
  return strip;
}

/* A row of fields `rows` rows tall: its label line over its box; under a plain field's height (a checkbox) one line. */
function skeletonField(rows) {
  const height = Math.max(20, Math.round((rows || 1) * ROW_PX - 16));
  const field = el("div", "el-c-skel-field");
  field.style.height = `${height}px`;
  if (height < 56) field.append(el("span", "el-skel el-skel-line el-c-skel-label"));
  else field.append(el("span", "el-skel el-skel-line el-c-skel-label"), el("span", "el-skel el-c-skel-input"));
  return field;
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
    this.loads = 0; // counts the fragments asked for: an answer that waited for its media is swapped only if current
    this.before = 0; // a dialog's height when a fragment came in: fit() moves from it to the fragment's own
    this.fresh = false; // the form as it loaded (a GET), untouched by a post: its shape is worth remembering
    this.fitting = null; // ends the running fit (its timer and listener)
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

  /* The loading shell: the title, a skeleton of the form (its `plan`, or a confirmation's lines), Cancel and the
   * primary's place; the fragment replaces it. */
  shell(title, { plan = PLAIN, body: tone = "sub" } = {}) {
    const text = words(this.host);
    const frame = el("div", "el-c el-c-loading");
    frame.dataset.uiFrame = "";
    frame.dataset.body = tone;
    const head = el("header", "el-c-head");
    const heading = el("h2", "el-c-title", title || text.loading);
    heading.id = `ui-${this.kind}-title`;
    const titles = el("div", "el-c-heading"); // as the form's header: × at the right, where it will be
    titles.append(heading);
    head.append(titles, closeButton(text.close));
    const body = el("div", "el-c-body el-c-skeleton");
    body.setAttribute("aria-busy", "true");
    const status = el("span", "el-sr", text.loading);
    status.setAttribute("role", "status");
    body.append(status, ...skeletonOf(plan));
    const foot = el("footer", "el-c-foot");
    const cancel = el("button", "el-btn el-btn-sm", text.cancel);
    cancel.type = "button";
    cancel.dataset.uiCancel = "";
    const primary = el("span", "el-skel el-c-skel-submit");
    primary.setAttribute("aria-hidden", "true");
    foot.append(cancel, primary);
    frame.append(head, body, foot);
    return frame;
  }

  failed(retry) {
    const text = words(this.host);
    const frame = this.shell(this.frame()?.querySelector(".el-c-title")?.textContent || "");
    const body = frame.querySelector(".el-c-body");
    body.className = "el-c-body el-c-wait";
    body.removeAttribute("aria-busy");
    frame.querySelector(".el-c-skel-submit")?.remove();
    body.replaceChildren(el("p", "el-c-failed", text.failed));
    const again = el("button", "el-btn el-btn-sm", text.retry);
    again.type = "button";
    again.addEventListener("click", retry);
    body.append(again);
    this.slot.replaceChildren(frame);
    again.focus({ preventScroll: true });
  }

  size(value) {
    const wanted = SIZES.includes(value) ? value : "";
    if (wanted) this.panel.dataset.size = wanted;
    else delete this.panel.dataset.size;
  }

  async load(url, options = {}) {
    const changed = this.open && isDirty(this.slot);
    if (changed && !(await confirmLeave(this.slot, GUARD))) return;
    if (this.open && !changed) this.measure(); // the form it leaves, as it loaded
    this.url = url;
    this.loads += 1;
    this.fresh = false;
    const known = shapeOf(this.kind, url);
    const size = options.size || known?.size;
    const small = size === "sm" && this.kind === "dialog"; // a confirmation, by default (frame.html)
    const hinted = planOf(options.rows || "");
    const plan = known?.plan || (hinted?.length ? hinted : (small ? [] : PLAIN));
    const skeleton = { plan, body: known?.body || (small ? "plain" : "sub") };
    this.size(size);
    this.slot.replaceChildren(this.shell(options.title, skeleton));
    this.hold(known?.h);
    this.labelled();
    if (!this.open) this.show(options.opener);
    this.panel.focus({ preventScroll: true });
    const request = () => window.htmx.ajax("GET", url, {
      source: this.slot, target: this.slot, swap: "innerHTML", headers: { "X-UI-Container": this.kind },
    });
    this.retry = () => {
      this.slot.replaceChildren(this.shell(options.title, skeleton));
      request();
    };
    request();
  }

  /* Whether its height follows its content: a dialog's does; a drawer is full height. */
  get fits() {
    return this.kind === "dialog";
  }

  /* A height of its own (px), or none: its content's. Its body fills it meanwhile (containers.css). */
  pin(height) {
    this.panel.style.height = height ? `${height}px` : "";
    this.panel.classList.toggle("el-c-pinned", Boolean(height));
  }

  /* While it loads: the height the same form last took (never more than the panel may be). */
  hold(height) {
    this.stopFit();
    if (!this.fits || !height) {
      this.pin(0);
      return;
    }
    const most = Number.parseFloat(window.getComputedStyle(this.panel).maxHeight);
    this.pin(Math.min(height, Number.isFinite(most) ? most : Infinity, window.innerHeight));
  }

  /* A fragment comes in (htmx:beforeSwap): a dialog keeps its height through the swap, for fit() to move from. */
  arriving(fresh) {
    this.fresh = fresh;
    this.stopFit();
    this.before = this.fits && this.open ? this.panel.offsetHeight : 0;
    if (this.before) this.pin(this.before);
  }

  /* The fragment is in: a frame later (its widgets set up by then), a dialog moves from the height it had to the
   * fragment's own in a short transition (none with reduced motion), and the form's shape is remembered. */
  fit() {
    const before = this.before;
    const frame = this.frame();
    this.before = 0;
    requestAnimationFrame(() => {
      if (this.frame() !== frame) return; // another fragment, or closed
      this.pin(0);
      const after = this.panel.offsetHeight;
      this.measure();
      if (!before || Math.abs(after - before) < 4 || reducedMotion() || !this.open) {
        this.overflow();
        return;
      }
      this.pin(before);
      void this.panel.offsetHeight; // the start, laid out
      this.panel.classList.add("el-c-fitting");
      this.pin(after);
      const end = (event) => {
        if (event && (event.target !== this.panel || event.propertyName !== "height")) return;
        this.stopFit();
        this.pin(0);
        this.overflow();
      };
      const timer = setTimeout(end, FIT_MS + 80);
      this.panel.addEventListener("transitionend", end);
      this.fitting = () => {
        clearTimeout(timer);
        this.panel.removeEventListener("transitionend", end);
        this.panel.classList.remove("el-c-fitting");
      };
    });
  }

  stopFit() {
    this.fitting?.();
    this.fitting = null;
  }

  /* The form's shape, for the next time the same form opens: as it loaded and settled, never once a post changed it,
   * while it has changes or errors, or mid-transition. */
  measure() {
    const frame = this.frame();
    if (!frame || !this.fresh || !this.url || frame.classList.contains("el-c-loading") || this.fitting) return;
    if (this.panel.style.height || isDirty(this.slot) || frame.querySelector(".el-field-bad, .el-c-errors")) return;
    remember(this.kind, this.url, {
      h: this.fits ? this.panel.offsetHeight : 0,
      plan: measuredPlan(frame),
      size: this.panel.dataset.size || "",
      body: frame.dataset.body === "plain" ? "plain" : "sub",
    });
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
    if (frame.dataset.uiSize !== undefined) this.size(frame.dataset.uiSize);
    this.fit();
    this.labelled();
    if (!isMac()) frame.querySelectorAll("[data-ui-mod-enter]").forEach((kbd) => { kbd.textContent = "Ctrl ↵"; });
    setUpWidgets(frame);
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
    this.measure(); // its widgets and images settled by now: the next one opens at it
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
      this.stopFit();
      this.pin(0);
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

  /* Out of the address at once, for a page about to load again from it: the drawer's entry becomes the page's own
   * address (Back then goes to the page as it was before the drawer opened). */
  dropAddress() {
    this.pushed = false;
    if (!new URL(window.location.href).searchParams.has(PARAM)) return;
    const state = { ...(window.history.state || {}) };
    delete state.uiDrawer;
    window.history.replaceState(state, "", baseUrl());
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
    this.fresh = false; // what was saved isn't the form's shape as it opens
    const form = this.form();
    if (form) window.dispatchEvent(new CustomEvent(RELEASE, { detail: form }));
    const regions = savedRegions(detail?.refresh);
    const reload = !regions.length && !document.querySelector(SELF_REFRESH);
    if (reload && this.kind === "drawer") this.dropAddress();
    const back = this.close({ refocus: false, history: !reload });
    pendingFocus = back;
    if (reload) window.location.reload();
    else refresh(regions);
    focus(back);
  }

  created(detail) {
    this.fresh = false;
    const back = this.close();
    find(back)?.dispatchEvent(new CustomEvent("ui-created", { bubbles: true, detail }));
  }
}

/* What a saved change shows on: the regions named, else the page's [data-ui-refresh] ones (regions that listen for
 * ui:saved themselves need nothing; a page with neither loads again: Container.saved). */
function savedRegions(ids) {
  const outside = (node) => node && !node.closest("[data-ui-host]");
  const named = (ids || []).map((id) => document.getElementById(id)).filter(outside);
  if (named.length || (ids || []).length) return named;
  return [...document.querySelectorAll("[data-ui-refresh]")].filter(outside);
}

/* Each region loaded again from the page's own address (each is a partial of the page: HX-Target picks it,
 * ui/htmx.py; radiocrestin.ro, for upstream: a region without one picks itself out of the whole page, as a record
 * page's section after its dialog saved). */
function refresh(regions) {
  const base = baseUrl();
  for (const region of regions) {
    const select = region.id ? `#${CSS.escape(region.id)}` : undefined;
    window.htmx.ajax("GET", base.pathname + base.search, { source: region, target: region, swap: "outerHTML", select });
  }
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
    // radiocrestin.ro, for upstream: a drawer opened from the dialog takes its place (a review's "Change details").
    const dialog = containers.dialog;
    if (dialog?.open && options.opener && dialog.slot.contains(options.opener)) dialog.close({ refocus: false });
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
  openContainer(kind, url, { opener: link, size: link.dataset.uiSize, rows: link.dataset.uiRows, title: titleOf(link) });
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

/* Escape in Django's autocomplete (select2) in a container: the first closes its list, as select2 does, the next one
 * closes the container, as Escape anywhere else in it. A multiple select's search field keeps its keys from the page
 * (select2 stops their propagation), so this listens in the capture phase, before select2. radiocrestin.ro, for
 * upstream (the user: "first Escape closes the dropdown, a second Escape closes the modal"). */
function onSelect2Escape(event) {
  if (event.key !== "Escape" || event.defaultPrevented) return;
  const widget = event.target.closest?.(".select2-container");
  if (!widget || widget.classList.contains("select2-container--open")) return; // open: select2 closes its list
  const current = top();
  if (!current || !current.panel.contains(widget) || document.querySelector("dialog[open]")) return;
  event.preventDefault();
  current.dismiss();
}

/* Focus that lands on the page behind the top container comes back in. A native dialog over it keeps its own, and
 * so does what a widget opens at the end of <body> (select2's dropdown and its search field). */
function onFocusIn(event) {
  const current = top();
  if (!current || current.panel.contains(event.target)) return;
  if (!event.target.closest?.(BEHIND) || event.target.closest("dialog, #modal-content, .el-toasts, .el-tip")) return;
  current.focusIn();
}

function onPopState(event) {
  const drawer = containers.drawer;
  if (!drawer) return;
  if (drawer.expectPop) {
    drawer.expectPop = false;
    event.stopImmediatePropagation(); // our own Back over the drawer's entry: nothing for htmx to restore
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
    owner.arriving(false); // the form with its errors: not its shape
    return;
  }
  const loading = (requestConfig?.verb || "get").toLowerCase() === "get";
  if (xhr.status >= 200 && xhr.status < 300 && xhr.status !== 204 && loading && !xhr.responseText.includes("data-ui-frame")) {
    // No container body (a page that doesn't know containers): it opens as a page.
    event.detail.shouldSwap = false;
    window.location.assign(requestConfig.path);
    return;
  }
  if (!event.detail.shouldSwap) return;
  // Only the container's own address, as it loads, is its shape: not a post's answer (a wizard's next step), nor what
  // a link inside it loads there.
  owner.arriving(loading && requestConfig?.path === owner.url);
  afterMedia(event, owner);
}

/* A frame whose widgets need files the page hasn't loaded yet: swapped in once they are (the loading shell stays
 * meanwhile), unless another fragment was asked for or the container closed by then. */
function afterMedia(event, owner) {
  const template = mediaIn(event.detail.xhr.responseText);
  if (!template || !missing(template)) return;
  event.detail.shouldSwap = false;
  const html = event.detail.xhr.responseText;
  const asked = owner.loads;
  loadMedia(template).then(() => {
    if (owner.loads !== asked || !owner.open) return;
    window.htmx.swap(owner.slot, html, { swapStyle: "innerHTML" }, { eventInfo: event.detail, contextElement: owner.slot });
  });
}

/* "Open as page": the same form as a full page (its widgets' files in its head), after asking while it has changes;
 * with a modifier key, a new tab as any link. */
async function onPageLink(event) {
  const link = event.target.closest?.("a[data-ui-page]");
  const container = link && containerOf(link);
  if (!container || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  event.stopImmediatePropagation(); // before the leave guard and htmx's boost: a boosted swap wouldn't load its head
  if (isDirty(container.slot) && !(await confirmLeave(container.slot, GUARD))) return;
  const form = container.form();
  if (form) window.dispatchEvent(new CustomEvent(RELEASE, { detail: form }));
  window.location.assign(link.href);
}

function onAfterSettle(event) {
  const container = Object.values(containers).find((c) => c.slot === event.detail.target);
  if (container) {
    container.settled();
    return;
  }
  if (pendingFocus && focus(pendingFocus)) pendingFocus = null;
}

/* A page that loads its content again in place keeps the person's place. The new content goes in before the old one
 * leaves, and the browser's scroll anchoring follows the old one down, to the page's end. radiocrestin.ro, for
 * upstream. */
let place = 0;

function keepPlace(event) {
  if (!event.detail.target?.matches?.(SELF_REFRESH)) return;
  if (event.type === "htmx:beforeSwap") place = window.scrollY;
  else if (window.scrollY !== place) window.scrollTo({ top: place, behavior: "instant" });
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
  document.addEventListener("click", onPageLink, true);
  window.addEventListener("popstate", onPopState, true);
  document.addEventListener("keydown", onKey);
  document.addEventListener("keydown", onSelect2Escape, true);
  document.addEventListener("focusin", onFocusIn);
  document.addEventListener("htmx:beforeSwap", onBeforeSwap);
  document.addEventListener("htmx:beforeSwap", keepPlace);
  document.addEventListener("htmx:afterSwap", keepPlace);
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
  } else {
    openNow();
  }
}

/* radiocrestin.ro, for upstream: a link marked data-ui-open-now="<param>" opens its container as the page loads (the
 * address asked for it: a station's review, ?review=1); the param leaves the address, so a reload doesn't open it
 * again. */
function openNow() {
  const open = () => {
    const link = document.querySelector("[data-ui-open-now]");
    if (!link) return;
    const address = new URL(window.location.href);
    if (link.dataset.uiOpenNow) address.searchParams.delete(link.dataset.uiOpenNow);
    window.history.replaceState(window.history.state, "", address);
    link.click();
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", open, { once: true });
  else open();
}
