/* The document editor (ui/editor.py, themes/base/templates/ui/editor/; DESIGN_SYSTEM.md §8 Editor).
 *
 * elEditor, on the editor page (#ui-editor):
 * - Every committed change (a field's change event, a line saved, a choice picked), 500 ms later: the preview is
 *   drawn again from what the form holds, and with autosave (data-autosave) the draft is saved through the admin's
 *   own change form ("Draft saved at 14:20"). The first save of a new record gives the record's editor address
 *   (history.replaceState), title and preview; each save gives what the page now shows (ui_seen) and the line items
 *   with their keys. Saves run one after another. A save with errors draws the form again with them.
 * - The key field (data-key-field): the sections after it (data-ed-after-key) are inert until it has a value.
 * - Line items: ✎ opens a line's sub-form in place (focus mode: the rest fades and is inert, the primary waits),
 *   with live maths ("€1,200.00 × 1 = €1,200.00"); Cancel puts its values back (a new line goes away); "Add item"
 *   commits it (saved with autosave, else checked and drawn again by the server); "… and add another" then opens
 *   "Find or add an item" again. A line with errors comes back open, the focus on the first error.
 * - "Find or add an item": a combobox. Its first option, highlighted, adds what was typed as a new line (Enter);
 *   then the catalogue's matches (data-catalogue-url, ?q=&currency=), each with the line's starting values.
 * - The primary ("Review invoice"), or ⌘/Ctrl+Enter: saves, then opens the review dialog (or goes to the record's
 *   page). ✕ goes to the record's page once a pending save is done; without autosave the page's leave guard asks.
 * - "Hide preview" / "Show preview", remembered in this browser; on a phone the preview is a pane of its own.
 *
 * elPreview: a preview's tabs and its iframe (preview_frame.html): data-live draws it from #ui-editor-form (a POST,
 * nothing saved; window event "ui-preview-refresh", detail.url: a new address), otherwise from the saved record.
 * elReview: the review (a dialog of js/components/containers.js, 944 px): the primary's words follow the chosen option.
 */
import { openContainer } from "./containers.js";

const COMMIT_MS = 500;
const SEARCH_MS = 150;
const LOADING_MS = 200;
const PREVIEW_KEY = "ui-editor-preview";
const PHONE = "(max-width: 899px)";
const MIN_FRAME = 480;

async function post(url, body) {
  const response = await fetch(url, {
    method: "POST",
    body,
    credentials: "same-origin",
    headers: { "X-UI-Editor": "1", "HX-Request": "true" },
  });
  const redirect = response.headers.get("HX-Redirect") || response.headers.get("HX-Location");
  if (redirect) {
    window.location.assign(redirect.startsWith("{") ? JSON.parse(redirect).path : redirect);
    return null;
  }
  try {
    return { status: response.status, data: await response.json() };
  } catch {
    return { status: response.status, data: null };
  }
}

/* An element made from HTML (the first one). */
function fromHtml(html) {
  const template = document.createElement("template");
  template.innerHTML = html.trim();
  return template.content;
}

function focusFirst(box, selector = "[aria-invalid='true'], .el-field-bad :is(input, select, textarea)") {
  const target = box?.querySelector(selector);
  if (target) {
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "center", behavior: "smooth" });
    return true;
  }
  return false;
}

function money(amount, currency) {
  const lang = document.documentElement.lang || undefined;
  try {
    return new Intl.NumberFormat(lang, currency ? { style: "currency", currency } : { minimumFractionDigits: 2 }).format(amount);
  } catch {
    return amount.toFixed(2);
  }
}

function number(value) {
  const parsed = Number.parseFloat(String(value ?? "").replace(",", "."));
  return Number.isFinite(parsed) ? parsed : null;
}

export function editor() {
  // Plain variables, not Alpine data: Alpine would wrap the elements.
  let root;
  let form;
  let timer = null;
  let queue = Promise.resolve();
  let pending = 0; // saves asked for and not done
  let openLine = null;
  let snapshot = null;
  let searchTimer = null;
  let searchAsked = 0;

  const $ = (selector) => root.querySelector(selector);
  const autosave = () => root.dataset.autosave === "1";
  const keyed = () => root.dataset.keyed === "1";
  const status = (text) => {
    const box = $("[data-ed-status]");
    if (box) box.textContent = text;
  };

  function setKeyed(on) {
    root.dataset.keyed = on ? "1" : "";
    form.querySelectorAll("[data-ed-after-key]").forEach((section) => { section.inert = !on; });
    waitSubmit();
  }

  /* The primary waits for the key field and while a line is open (Stripe shows it faded, doing nothing). */
  function waitSubmit() {
    $("[data-ed-submit]")?.toggleAttribute("disabled", !keyed() || Boolean(openLine));
  }

  function linesBox(element) {
    return element.closest("[data-ed-lines]");
  }

  // ------------------------------------------------------------------------------------------- commits and saves
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(commit, COMMIT_MS);
  }

  function commit() {
    timer = null;
    window.dispatchEvent(new CustomEvent("ui-preview-refresh"));
    if (autosave() && keyed()) save("autosave");
  }

  function save(action, extra = {}) {
    pending += 1;
    const run = queue.then(() => send(action, extra)).finally(() => { pending -= 1; });
    queue = run.catch(() => null);
    return run;
  }

  async function send(action, extra) {
    const body = new FormData(form);
    body.set("_ui_editor", action);
    Object.entries(extra).forEach(([key, value]) => body.set(key, value));
    if (action === "autosave") status(root.dataset.saving);
    const answer = await post(form.action, body);
    if (!answer) return null; // the page goes elsewhere
    const { data } = answer;
    if (data?.ok) {
      applySaved(data, action);
    } else if (data?.form) {
      replaceSections(data.form);
      if (autosave()) status(root.dataset.saveFailed);
    } else if (data?.lines) {
      replaceLines(data.lines);
    } else if (data?.error) {
      status(data.error);
    } else if (autosave()) {
      status(root.dataset.saveFailed);
    }
    return data;
  }

  /* What a save gave back: the record's address and title (its first save), the time, what the page now shows,
   * the line items with their keys. */
  function applySaved(data, action) {
    if (data.url && new URL(form.action, window.location.href).pathname !== data.url) {
      form.action = data.url;
      window.history.replaceState(window.history.state, "", data.url);
      const title = $("[data-ed-title]");
      if (title && data.title) {
        document.title = document.title.replace(title.textContent, data.title);
        title.textContent = data.title;
      }
      if (data.record) $("[data-ed-close]")?.setAttribute("href", data.record);
      if (data.preview) window.dispatchEvent(new CustomEvent("ui-preview-refresh", { detail: { url: data.preview, quiet: true } }));
    }
    if (data.status && autosave()) status(data.status);
    if (typeof data.seen === "string") {
      let seen = form.querySelector("[data-ed-seen]");
      if (!seen && data.seen) {
        seen = document.createElement("input");
        seen.type = "hidden";
        seen.name = "_ui_seen";
        seen.dataset.edSeen = "";
        form.prepend(seen);
      }
      if (seen) seen.value = data.seen;
    }
    if (data.lines && !openLine) replaceLines(data.lines);
    if (!autosave() && action !== "lines") window.dispatchEvent(new CustomEvent("ui-dirty-release", { detail: form }));
  }

  function replaceSections(html) {
    const old = form.querySelector("#ui-editor-sections");
    if (!old) return;
    old.replaceWith(fromHtml(html));
    openLine = null;
    form.classList.remove("el-ed-focus");
    setKeyed(keyed());
    reopenFromServer() || focusFirst(form);
  }

  function replaceLines(html) {
    const fresh = fromHtml(html);
    fresh.querySelectorAll("[data-ed-lines]").forEach((box) => {
      document.getElementById(box.id)?.replaceWith(box);
    });
  }

  /* A line the server drew open (errors): focus mode again, on its first error. */
  function reopenFromServer() {
    const box = form.querySelector("[data-ed-lines][data-open-line]");
    if (!box) return false;
    const line = box.querySelector(`[data-ed-line="${box.dataset.openLine}"]`);
    if (!line) return false;
    enterLine(line, { restoring: true });
    focusFirst(line);
    return true;
  }

  // ------------------------------------------------------------------------------------------- line items
  function lineFields(line) {
    return [...line.querySelectorAll("input:not([type=hidden]), select, textarea")];
  }

  function enterLine(line, { restoring = false } = {}) {
    if (openLine && openLine !== line) leaveLine(openLine);
    openLine = line;
    if (!restoring || !snapshot) {
      snapshot = lineFields(line).map((field) => [field, field.type === "checkbox" ? field.checked : field.value]);
    }
    line.dataset.open = "";
    line.querySelector(".el-ed-line-sum")?.setAttribute("hidden", "");
    line.querySelector(".el-ed-line-form")?.removeAttribute("hidden");
    form.classList.add("el-ed-focus");
    form.querySelectorAll(".el-ed-section").forEach((section) => {
      if (!section.contains(line)) section.inert = true;
    });
    const box = linesBox(line);
    box?.querySelectorAll("[data-ed-line], [data-ed-finder]").forEach((other) => {
      if (other !== line) other.inert = true;
    });
    waitSubmit();
    maths(line);
  }

  function leaveLine(line) {
    delete line.dataset.open;
    line.querySelector(".el-ed-line-sum")?.removeAttribute("hidden");
    line.querySelector(".el-ed-line-form")?.setAttribute("hidden", "");
    form.classList.remove("el-ed-focus");
    form.querySelectorAll(".el-ed-section").forEach((section) => { section.inert = false; });
    setKeyed(keyed());
    linesBox(line)?.querySelectorAll("[data-ed-line], [data-ed-finder]").forEach((other) => { other.inert = false; });
    if (openLine === line) {
      openLine = null;
      snapshot = null;
    }
    waitSubmit();
  }

  function total(box) {
    return box.querySelector(`input[name="${box.dataset.prefix}-TOTAL_FORMS"]`);
  }

  function addLine(box, values) {
    const template = box.querySelector("template[data-ed-line-template]");
    const count = total(box);
    if (!template || !count) return;
    const index = Number(count.value);
    const line = fromHtml(template.innerHTML.replaceAll("__prefix__", String(index))).firstElementChild;
    line.dataset.new = "";
    box.querySelector("[data-ed-line-list]").append(line);
    count.value = String(index + 1);
    Object.entries(values).forEach(([name, value]) => {
      const field = line.querySelector(`[name="${box.dataset.prefix}-${index}-${name}"]`);
      if (field) field.value = value;
    });
    snapshot = null;
    enterLine(line);
    const empty = lineFields(line).find((field) => !field.value && field.type !== "checkbox");
    (empty || line.querySelector(".el-ed-line-qty-field input") || lineFields(line)[0])?.focus();
  }

  function cancelLine(line) {
    const box = linesBox(line);
    if ("new" in line.dataset) {
      leaveLine(line);
      line.remove();
      const count = total(box);
      if (count) count.value = String(Math.max(Number(count.value) - 1, 0));
    } else {
      (snapshot || []).forEach(([field, value]) => {
        if (field.type === "checkbox") field.checked = value;
        else field.value = value;
      });
      leaveLine(line);
      line.querySelector("[data-ed-line-edit]")?.focus();
    }
  }

  async function commitLine(line, another) {
    const box = linesBox(line);
    const prefix = box.dataset.prefix;
    const button = line.querySelector(another ? "[data-ed-line-commit='another']" : "[data-ed-line-commit]:not([data-ed-line-commit='another'])");
    button?.setAttribute("aria-busy", "true");
    lineFields(line).forEach((field) => { field.readOnly = true; });
    const changed = form.querySelector("[data-ed-lines-changed]");
    if (changed) changed.value = String(Number(changed.value || 0) + 1);
    const data = await save(autosave() ? "autosave" : "lines", { _ui_line: line.dataset.edLine, _ui_prefix: prefix });
    button?.removeAttribute("aria-busy");
    lineFields(line).forEach((field) => { field.readOnly = false; });
    if (!data) return;
    if (data.ok) {
      if (openLine) leaveLine(openLine);
      if (data.lines) replaceLines(data.lines);
      window.dispatchEvent(new CustomEvent("ui-preview-refresh"));
      const finder = document.getElementById(`ui-editor-lines-${prefix}`)?.querySelector("[data-ed-finder-input]");
      if (another && finder) {
        finder.focus();
        openFinder(finder);
      } else {
        document.getElementById(`ui-editor-lines-${prefix}`)?.querySelector("[data-ed-line]:last-of-type [data-ed-line-edit]")?.focus();
      }
    } else if (!data.form) {
      openLine = null;
      form.classList.remove("el-ed-focus");
      reopenFromServer();
    }
  }

  function removeLine(line) {
    const remove = line.querySelector("input[name$='-DELETE']");
    if (remove) remove.checked = true;
    commitLine(line, false);
  }

  function maths(line) {
    const out = line.querySelector("[data-ed-maths]");
    if (!out) return;
    const quantity = number(line.querySelector(".el-ed-line-qty-field input")?.value);
    const price = number(line.querySelector(".el-ed-line-price-field input")?.value);
    const currencyName = root.dataset.currencyField;
    const currency = currencyName ? form.elements.namedItem(currencyName)?.value : "";
    if (quantity === null || price === null) {
      out.textContent = "";
      return;
    }
    out.textContent = `${money(price, currency)} × ${quantity} = ${money(price * quantity, currency)}`;
  }

  // ------------------------------------------------------------------------------------------- the finder
  function finderParts(input) {
    const finder = input.closest("[data-ed-finder]");
    return { finder, list: finder.querySelector("[data-ed-finder-list]") };
  }

  function options(list) {
    return [...list.querySelectorAll("[role=option]")];
  }

  function activate(input, option) {
    const { list } = finderParts(input);
    options(list).forEach((item) => item.setAttribute("aria-selected", item === option ? "true" : "false"));
    if (option) {
      input.setAttribute("aria-activedescendant", option.id);
      option.scrollIntoView({ block: "nearest" });
    } else {
      input.removeAttribute("aria-activedescendant");
    }
  }

  function openFinder(input) {
    const { list } = finderParts(input);
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    labelNew(input);
    activate(input, list.querySelector("[data-ed-new]"));
    search(input);
  }

  function closeFinder(input) {
    const { list } = finderParts(input);
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  function labelNew(input) {
    const { list } = finderParts(input);
    const text = input.value.trim();
    const label = list.querySelector("[data-ed-new-text]");
    if (label) label.textContent = text ? root.dataset.newLineNamed.replace("{text}", text) : root.dataset.newLine;
  }

  function search(input) {
    clearTimeout(searchTimer);
    const url = root.dataset.catalogueUrl;
    if (!url) return;
    searchTimer = setTimeout(async () => {
      const asked = ++searchAsked;
      const query = new URLSearchParams({ q: input.value.trim() });
      const currency = form.elements.namedItem(root.dataset.currencyField || "")?.value;
      if (currency) query.set("currency", currency); // matches in the document's currency
      const response = await fetch(`${url}?${query}`, {
        credentials: "same-origin",
        headers: { "HX-Request": "true" },
      });
      if (asked !== searchAsked || !response.ok) return;
      const { list } = finderParts(input);
      list.querySelectorAll("[data-values]").forEach((item) => item.remove());
      list.append(fromHtml(await response.text()));
      const prefix = linesBox(input).dataset.prefix;
      list.querySelectorAll("[data-values]").forEach((item) => { item.id = `${prefix}-${item.id}`; });
    }, SEARCH_MS);
  }

  function pick(input, option) {
    const box = linesBox(input);
    let values = {};
    if (option.hasAttribute("data-ed-new")) {
      if (input.value.trim()) values[box.dataset.titleField] = input.value.trim();
    } else {
      try {
        values = JSON.parse(option.dataset.values || "{}");
      } catch {
        values = {};
      }
    }
    input.value = "";
    closeFinder(input);
    addLine(box, values);
  }

  function finderKey(event) {
    const input = event.target;
    const { list } = finderParts(input);
    const items = options(list);
    const at = items.findIndex((item) => item.getAttribute("aria-selected") === "true");
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (list.hidden) openFinder(input);
      const step = event.key === "ArrowDown" ? 1 : -1;
      activate(input, items[(at + step + items.length) % items.length]);
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (list.hidden) openFinder(input);
      else if (items[at]) pick(input, items[at]);
    } else if (event.key === "Escape") {
      if (!list.hidden) {
        event.stopPropagation();
        closeFinder(input);
      }
    } else if (event.key === "Tab") {
      closeFinder(input);
    }
  }

  // ------------------------------------------------------------------------------------------- review, close, preview
  async function review() {
    if (openLine) {
      focusFirst(openLine, "input, select, textarea");
      return;
    }
    clearTimeout(timer);
    timer = null;
    const button = $("[data-ed-submit]");
    button?.setAttribute("aria-busy", "true");
    const data = await save("review");
    button?.removeAttribute("aria-busy");
    if (!data?.ok) return;
    if (data.review) {
      openContainer("dialog", data.review, { size: "lg", opener: button });
    } else if (data.redirect) {
      window.location.assign(data.redirect);
    }
  }

  async function close(event) {
    if (!autosave() || (!timer && pending === 0)) return;
    event.preventDefault();
    if (timer) commit();
    await queue;
    window.location.assign(event.currentTarget.href);
  }

  function showPreview(shown, remember = true) {
    root.classList.toggle("el-ed-no-preview", !shown);
    const button = $("[data-ed-preview-toggle]");
    if (button) {
      button.textContent = shown ? root.dataset.hidePreview : root.dataset.showPreview;
      button.setAttribute("aria-expanded", shown ? "true" : "false");
    }
    if (remember && !window.matchMedia(PHONE).matches) {
      try {
        window.localStorage.setItem(PREVIEW_KEY, shown ? "shown" : "hidden");
      } catch {
        /* storage off: not remembered */
      }
    }
  }

  // ------------------------------------------------------------------------------------------- wiring
  function onClick(event) {
    const target = event.target;
    const line = target.closest("[data-ed-line]");
    if (target.closest("[data-ed-line-edit]") && line) enterLine(line);
    else if (target.closest("[data-ed-line-cancel]") && line) cancelLine(line);
    else if (target.closest("[data-ed-line-remove]") && line) removeLine(line);
    else if (target.closest("[data-ed-line-commit]") && line) {
      commitLine(line, target.closest("[data-ed-line-commit]").dataset.edLineCommit === "another");
    } else if (target.closest("[data-ed-finder] [role=option]")) {
      const input = target.closest("[data-ed-finder]").querySelector("[data-ed-finder-input]");
      pick(input, target.closest("[role=option]"));
    }
  }

  function onChange(event) {
    const target = event.target;
    if (target.closest("[data-ed-finder]")) return;
    if (target.closest("[data-ed-line][data-open]")) return; // committed with the line
    if (target.name && target.name === root.dataset.keyField) setKeyed(Boolean(target.value));
    if (target.name === root.dataset.currencyField && openLine) maths(openLine);
    schedule();
  }

  return {
    init() {
      root = this.$root;
      form = root.querySelector("#ui-editor-form");
      if (!form) return;
      const submit = $("[data-ed-submit]");
      if (submit) {
        submit.type = "button"; // the script saves and reviews; without it the button posts the form
        submit.addEventListener("click", review);
      }
      const marker = document.createElement("input");
      marker.type = "text";
      marker.hidden = true;
      marker.name = "_ui_lines_changed";
      marker.value = "0";
      marker.dataset.edLinesChanged = "";
      marker.tabIndex = -1;
      marker.setAttribute("aria-hidden", "true");
      form.prepend(marker); // without autosave a committed line counts as a change (the leave guard)
      form.addEventListener("change", onChange);
      form.addEventListener("input", (event) => {
        const line = event.target.closest("[data-ed-line][data-open]");
        if (line) maths(line);
        const finder = event.target.closest("[data-ed-finder-input]");
        if (finder) {
          if (finderParts(finder).list.hidden) openFinder(finder);
          labelNew(finder);
          activate(finder, finderParts(finder).list.querySelector("[data-ed-new]"));
          search(finder);
        }
      });
      form.addEventListener("click", onClick);
      form.addEventListener("focusin", (event) => {
        const finder = event.target.closest("[data-ed-finder-input]");
        if (finder) openFinder(finder);
      });
      form.addEventListener("focusout", (event) => {
        const finder = event.target.closest("[data-ed-finder-input]");
        if (finder && !finder.closest("[data-ed-finder]").contains(event.relatedTarget)) {
          setTimeout(() => { if (document.activeElement !== finder) closeFinder(finder); }, 120);
        }
      });
      form.addEventListener("mousedown", (event) => {
        if (event.target.closest("[data-ed-finder] [role=option]")) event.preventDefault(); // the input keeps focus
      });
      form.addEventListener("keydown", (event) => {
        if (event.target.matches("[data-ed-finder-input]")) {
          finderKey(event);
          return;
        }
        const line = event.target.closest("[data-ed-line][data-open]");
        if (line && event.key === "Escape") {
          event.preventDefault();
          cancelLine(line);
        } else if (line && event.key === "Enter" && event.target.tagName === "INPUT") {
          event.preventDefault();
          commitLine(line, false);
        } else if (!line && event.key === "Enter" && event.target.tagName === "INPUT" && event.target.type !== "submit") {
          event.preventDefault(); // Enter in a field never posts the whole editor
        }
      });
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        review();
      });
      root.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey)) return;
        event.preventDefault();
        if (openLine) commitLine(openLine, false);
        else review();
      });
      $("[data-ed-close]")?.addEventListener("click", close);
      const toggle = $("[data-ed-preview-toggle]");
      if (toggle) {
        toggle.hidden = false;
        toggle.addEventListener("click", () => showPreview(root.classList.contains("el-ed-no-preview")));
        let stored = null;
        try {
          stored = window.localStorage.getItem(PREVIEW_KEY);
        } catch {
          stored = null;
        }
        showPreview(window.matchMedia(PHONE).matches ? false : stored !== "hidden", false);
      }
      setKeyed(keyed());
      reopenFromServer();
    },
  };
}

export function preview() {
  return {
    init() {
      const box = this.$root;
      const frame = box.querySelector("[data-ed-frame]");
      const loading = box.querySelector("[data-ed-loading]");
      const live = box.hasAttribute("data-live");
      let url = box.dataset.previewUrl;
      let tab = box.dataset.tab;
      let asked = 0;
      let slow = null;

      const busy = (on) => {
        clearTimeout(slow);
        if (on) slow = setTimeout(() => { loading.hidden = false; }, LOADING_MS);
        else loading.hidden = true;
      };

      async function load() {
        if (!frame || !tab) return;
        const address = `${url}${tab}/`;
        if (!live) {
          busy(true);
          frame.src = address;
          return;
        }
        const form = document.getElementById("ui-editor-form");
        if (!form) return;
        const mine = ++asked;
        busy(true);
        try {
          const body = new FormData(form);
          body.delete("_ui_seen");
          const response = await fetch(address, { method: "POST", body, credentials: "same-origin" });
          if (mine !== asked || !response.ok) return;
          frame.srcdoc = await response.text();
        } finally {
          if (mine === asked) busy(false);
        }
      }

      function select(button) {
        box.querySelectorAll("[data-ed-tab]").forEach((other) => {
          const on = other === button;
          other.setAttribute("aria-selected", on ? "true" : "false");
          other.tabIndex = on ? 0 : -1;
        });
        tab = button.dataset.edTab;
        frame.title = button.textContent.trim();
        box.querySelector("[role=tabpanel]")?.setAttribute("aria-labelledby", button.id);
        load();
      }

      // The iframe as tall as its document (same origin: srcdoc, or the saved record's page).
      frame?.addEventListener("load", () => {
        if (!live) busy(false);
        try {
          const page = frame.contentDocument?.documentElement;
          if (page) frame.style.height = `${Math.max(page.scrollHeight, MIN_FRAME)}px`;
        } catch {
          /* not readable: its own height */
        }
      });
      box.addEventListener("click", (event) => {
        const button = event.target.closest("[data-ed-tab]");
        if (button) select(button);
      });
      box.addEventListener("keydown", (event) => {
        const button = event.target.closest("[data-ed-tab]");
        if (!button || !["ArrowRight", "ArrowLeft"].includes(event.key)) return;
        const tabs = [...box.querySelectorAll("[data-ed-tab]")];
        const next = tabs[(tabs.indexOf(button) + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
        next.focus();
        select(next);
      });
      if (live) {
        window.addEventListener("ui-preview-refresh", (event) => {
          if (event.detail?.url) url = event.detail.url;
          if (!event.detail?.quiet) load();
        });
        load();
      } else if (frame && !frame.getAttribute("src")) {
        load();
      }
    },
  };
}

export function review() {
  return {
    init() {
      const box = this.$root;
      box.addEventListener("change", (event) => {
        if (event.target.name !== "mode") return;
        const label = box.querySelector("[data-review-primary] > span:not(.el-spinner)");
        if (label && event.target.dataset.primary) label.textContent = event.target.dataset.primary;
      });
    },
  };
}

/* elDerivedTotals: a derived document's items table (a credit note: templates showcase/invoice/credit_note.html;
 * DESIGN_SYSTEM.md §8 Editor "Derived document"). Each row has its box (data-derived-pick), quantity and amount
 * (data-derived-qty, data-derived-amount) and its unit price (data-unit); an unticked row's inputs are disabled (not
 * posted); a quantity sets its amount; the header box ticks all. The totals follow: data-derived-total,
 * data-derived-minus, data-derived-after (data-base less the total). An edited field drops its error; with none left
 * the footer's summary goes and the primary is enabled again. */
export function derivedTotals() {
  return {
    init() {
      const box = this.$root;
      const currency = box.dataset.currency || "";
      const base = number(box.dataset.base) || 0;
      const rows = [...box.querySelectorAll("[data-derived-row]")];
      const all = box.querySelector("[data-derived-all]");
      const show = (selector, text) => box.querySelectorAll(selector).forEach((out) => { out.textContent = text; });

      function sync() {
        let sum = 0;
        let picked = 0;
        rows.forEach((row) => {
          const on = Boolean(row.querySelector("[data-derived-pick]")?.checked);
          row.querySelectorAll("[data-derived-qty] input, [data-derived-amount] input").forEach((field) => { field.disabled = !on; });
          if (on) {
            picked += 1;
            sum += number(row.querySelector("[data-derived-amount] input")?.value) || 0;
          }
        });
        if (all) {
          all.checked = picked === rows.length;
          all.indeterminate = picked > 0 && picked < rows.length;
        }
        show("[data-derived-total]", money(sum, currency));
        show("[data-derived-minus]", `−${money(sum, currency)}`);
        show("[data-derived-after]", money(Math.max(base - sum, 0), currency));
      }

      function cleared(field) {
        const holder = field.closest(".el-field-bad, td") || field.parentElement;
        holder?.classList.remove("el-field-bad");
        holder?.querySelectorAll(".el-err").forEach((error) => error.remove());
        field.removeAttribute("aria-invalid");
        if (!box.querySelector(".el-err, .el-field-bad")) {
          box.querySelector("[data-derived-summary]")?.remove();
          box.querySelector("[data-derived-submit]")?.removeAttribute("disabled");
        }
      }

      box.addEventListener("input", (event) => {
        const row = event.target.closest("[data-derived-row]");
        if (row && event.target.closest("[data-derived-qty]")) {
          const quantity = number(event.target.value);
          const unit = number(row.dataset.unit);
          const amount = row.querySelector("[data-derived-amount] input");
          if (quantity !== null && unit !== null && amount) amount.value = (quantity * unit).toFixed(2);
        }
        cleared(event.target);
        sync();
      });
      box.addEventListener("change", (event) => {
        if (event.target.matches("[data-derived-all]")) {
          rows.forEach((row) => {
            const pick = row.querySelector("[data-derived-pick]");
            if (pick) pick.checked = event.target.checked;
          });
        }
        cleared(event.target);
        sync();
      });
      sync();
    },
  };
}
