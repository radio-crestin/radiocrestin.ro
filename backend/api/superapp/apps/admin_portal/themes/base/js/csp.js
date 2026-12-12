/* Alpine runs as its CSP build (the Content Security Policy allows
 * no eval). Its expressions are parsed, not evaluated: no arrow functions, no
 * globals (window, document, location, setTimeout, …). What templates used to
 * write inline is here, as directives and magics with plain names:
 *
 *   x-data="theme(...)"               Unfold's theme component (and the tab it opens), on <html>; its
 *                                     ROOT_NAMES are what every expression on the page can call by name
 *   x-data="searchCommand()"          Unfold's command palette
 *   x-data="unfoldArrayWidget"        unfold.contrib.forms' ArrayWidget (themes/base/template_overrides/unfold/forms/array.html)
 *   x-data="unfoldColorWidget"        Unfold's colour input (themes/base/template_overrides/unfold/widgets/color.html)
 *   x-select-model="name"             a select2 / related-field select writes its value into the form's
 *                                     conditional-fields data (ui_changeform_condition)
 *   x-to-modal                        the element's children into Unfold's modal, then it opens
 *   x-file-text="ref"                 a chosen file's text into $refs[ref] (trimmed)
 *   x-flash-step                      scroll to this step once, and drop ?flash= from the address
 *   x-scroll-focus                    into view, its first field focused
 *   x-code-submit                     a second-factor field: 6 digits send its form
 *   x-form-reset="expression"         run when the surrounding form is reset
 *   $focusSoon(selector)              focus a field of this component after the next render
 *   $scrollToId(id)                   scroll to an element by id after the next render
 *   $without(list, item)              the list without that item
 *   $closeModalSoon()                 close Unfold's modal after the click's own work (300 ms)
 *   $here()                           this page's path and query (for a form's action)
 *   $do(a, b, …)                      several things in one handler, in order (one expression each)
 *   $goKeepingHash(href)              go to a link and keep the address's #tab (Unfold's page links)
 *   $str(value)                       a value as text (aria-pressed="true"/"false")
 *   $uri(text)                        text for a URL's path or query
 *   x-details-remember="ref"          a <details> keeps its open state across a form's re-render
 *
 * Components with more to them are in components/ (elBulk, elEditCard),
 * registered in index.js like the others.
 */
import { closeModal, FIELD, reducedMotion, replaceAddress } from "./components/common.js";

/* Unfold's global functions its templates name in expressions (static/unfold/js/app.js; `moveRecords` is a
 * top-level const, on no object), resolved when called. lint/alpine_csp.mjs reads this list: these names count
 * as defined in every Unfold template. */
/* global getCurrentTab, sortRecords, moveRecords */
function unfoldFunction(name) {
  if (name === "getCurrentTab") return typeof getCurrentTab === "function" ? getCurrentTab : null;
  if (name === "sortRecords") return typeof sortRecords === "function" ? sortRecords : null;
  if (name === "moveRecords") return typeof moveRecords === "function" ? moveRecords : null;
  return null;
}
const unfoldGlobal = (name) => (...args) => unfoldFunction(name)?.(...args);
export const ROOT_NAMES = ["currentTab", "sortRecords", "moveRecords"];

export function registerCsp(Alpine) {
  // Unfold's global component functions (static/unfold/js/app.js), as Alpine data. The theme's data sits on <html>,
  // so every expression on the page reaches its ROOT_NAMES: Unfold's sortable lists and inlines call
  // sortRecords / moveRecords by name (x-on:end, x-sort:config).
  Alpine.data("theme", (initial) => ({
    ...window.theme(initial),
    currentTab: unfoldGlobal("getCurrentTab"),
    sortRecords: unfoldGlobal("sortRecords"),
    moveRecords: unfoldGlobal("moveRecords"),
  }));
  Alpine.data("searchCommand", () => window.searchCommand());

  // unfold.contrib.forms' ArrayWidget: rows to add and remove (its template wrote the steps inline).
  Alpine.data("unfoldArrayWidget", () => ({
    items: [],
    addRow() {
      this.items.push({ key: Date.now() + Math.random() });
    },
    removeRow(el) {
      el.parentElement.remove();
    },
    // A new row's input is named like the first one (the template row's name holds __prefix__).
    nameRow(el) {
      const input = el.getElementsByTagName("input")[0];
      const first = el.parentElement.getElementsByTagName("input")[0];
      if (input && first && input.name.includes("__prefix__")) input.name = first.name;
    },
  }));

  // Unfold's colour input: a swatch with the browser's picker over it, the value as text, and a reset.
  Alpine.data("unfoldColorWidget", () => ({
    color: "",
    init() {
      this.color = this.$el.dataset.value || "";
    },
    // The picker shows black while the field is empty: black picked then is no choice yet.
    pick(value) {
      if (this.color || value !== "#000000") this.color = value;
    },
  }));

  // Unfold's conditional fields read a select2 or related-field select through jQuery's change event.
  Alpine.directive("select-model", (el, { expression }, { cleanup }) => {
    const $ = window.django?.jQuery;
    const write = () => {
      const data = Alpine.$data(el);
      if (data) data[expression] = $ ? $(el).val() : el.value;
    };
    if ($) $(el).on("change", write);
    else el.addEventListener("change", write);
    cleanup(() => ($ ? $(el).off("change", write) : el.removeEventListener("change", write)));
  });

  Alpine.directive("to-modal", (el) => {
    Alpine.nextTick(() => {
      document.getElementById("modal-content")?.replaceChildren(...el.children);
      Alpine.$data(el).openModal = true;
    });
  });

  Alpine.directive("file-text", (el, { expression }) => {
    const read = async (event) => {
      const file = event.target.files?.[0];
      if (!file) return;
      const target = Alpine.$data(el).$refs?.[expression] || el.closest("form")?.querySelector(`[x-ref="${expression}"]`);
      if (target) target.value = (await file.text()).trim();
    };
    el.addEventListener("change", read);
  });

  Alpine.directive("flash-step", (el) => {
    Alpine.nextTick(() => {
      window.scrollTo({
        top: Math.max(0, el.getBoundingClientRect().top + window.scrollY - 96),
        behavior: reducedMotion() ? "auto" : "smooth",
      });
      replaceAddress(null, el.closest("[data-ui-live]"));
    });
  });

  Alpine.directive("scroll-focus", (el) => {
    Alpine.nextTick(() => {
      el.scrollIntoView({ block: "center" });
      el.querySelector(FIELD)?.focus({ preventScroll: true });
    });
  });

  // An authenticator code sends its form by itself: 6 digits and a short
  // pause (an 8-digit recovery code typed on is not cut off at 6).
  Alpine.directive("code-submit", (el, _directive, { cleanup }) => {
    let timer = 0;
    const check = () => {
      window.clearTimeout(timer);
      const digits = el.value.replace(/\s/g, "");
      if (!/^\d{6}$/.test(digits)) return;
      timer = window.setTimeout(() => {
        const form = el.form;
        // Not twice, nor while its button waits (e.g. for the playbooks' checks).
        if (el.value.replace(/\s/g, "") !== digits || !form || form.dataset.codeSent
          || form.querySelector("button[type=submit]:disabled")) return;
        el.value = digits;
        form.dataset.codeSent = "1";
        form.requestSubmit();
      }, 400);
    };
    el.addEventListener("input", check);
    cleanup(() => {
      window.clearTimeout(timer);
      el.removeEventListener("input", check);
    });
  });

  Alpine.directive("form-reset", (el, { expression }, { evaluateLater, cleanup }) => {
    const run = evaluateLater(expression);
    const form = el.closest("form");
    const handler = () => run();
    form?.addEventListener("reset", handler);
    cleanup(() => form?.removeEventListener("reset", handler));
  });

  Alpine.magic("focusSoon", (el) => (selector) =>
    Alpine.nextTick(() => Alpine.closestRoot(el)?.querySelector(selector)?.focus()));
  Alpine.magic("scrollToId", () => (id) =>
    Alpine.nextTick(() => document.getElementById(id)?.scrollIntoView({ block: "start" })));
  Alpine.magic("without", () => (list, item) => (list || []).filter((n) => n !== item));
  Alpine.magic("closeModalSoon", () => () => window.setTimeout(closeModal, 300));
  Alpine.magic("here", () => () => window.location.pathname + window.location.search);
  Alpine.magic("do", () => (...done) => done[done.length - 1]);
  Alpine.magic("str", () => (value) => String(value));
  Alpine.magic("uri", () => (text) => encodeURIComponent(text));
  Alpine.magic("goKeepingHash", () => (href) => {
    window.location.href = href + window.location.hash;
  });

  Alpine.directive("details-remember", (el, { expression }) => {
    const form = el.closest("form");
    if (form?.dataset.settingsOpen) el.open = true;
    el.addEventListener("toggle", () => {
      if (form) form.dataset.settingsOpen = el.open ? "1" : "";
      const field = expression ? form?.querySelector(`[x-ref="${expression}"]`) : null;
      if (field) field.value = el.open ? "1" : "";
    });
  });
}
