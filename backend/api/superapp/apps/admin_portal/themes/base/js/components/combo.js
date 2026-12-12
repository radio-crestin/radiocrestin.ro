/* The searchable selector: every
 * <select> on our pages becomes a button that opens a list with a search
 * field. The <select> stays in the form and keeps the value: picking sets
 * it and fires "input" and "change" (Unfold's filters, htmx triggers and
 * Django's scripts see a plain select change). Without JavaScript the
 * <select> itself shows (styled like the button: ui.widgets.Combo).
 *
 * - Our widget (ui/widgets/combo.html) and every other select
 *   (Unfold's filters, action and page-size pickers, dialogs, import/export)
 *   are upgraded, now and whenever new ones appear (htmx swaps, Alpine,
 *   Django's "add another" rows). Not upgraded: autocompletes (select2),
 *   Django's two-box selector, list boxes (size > 1), templates of inline
 *   rows (__prefix__), and anything marked data-no-combo.
 * - Keys: the button opens on Enter, Space, arrows or a typed letter (it
 *   starts the search); in the list arrows move, Enter picks, Esc closes and
 *   gives focus back, Tab closes. Several values (select multiple): a click
 *   or Enter ticks and the list stays open.
 * - The select's labels label the button (a click on one focuses it).
 *   Words come from <body data-combo-*> (skeleton.html).
 * - An option may carry a mark: data-icon (one of ICON) or data-color (a
 *   label colour); it shows in the list and in the button.
 * - Quick-create: a select with data-quick-add="<the related admin's add URL>" (ui/admin.py UIComboMixin, for whoever
 *   may add one) lists "+ Add “<typed>”" first while something is typed; it opens that add form in the dialog
 *   (containers.js) pre-filled from the text (?_quick=), and the new record, once added, is selected here. Not
 *   inside the dialog itself (no dialog over a dialog). */
import { openContainer } from "./containers.js";

const SKIP = [
  "[data-no-combo]",
  "[data-combo-ready]",
  "[size]:not([size='0']):not([size='1'])",
  ".admin-autocomplete",
  "[data-theme='admin-autocomplete']",
  ".select2-hidden-accessible",
  ".selector select",
  ".filtered",
  ".selectfilter", // Django's two-box selector before SelectFilter2 builds it
  ".selectfilterstacked",
].join(",");

const ICON = {
  search: '<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  updown: '<path d="m7 15 5 5 5-5"/><path d="m7 9 5-5 5 5"/>',
  // An option's own icon (data-icon on the option; ui/icons.py's paths, Lucide's drawings).
  monitor: '<rect width="20" height="14" x="2" y="3" rx="2"/><line x1="8" x2="16" y1="21" y2="21"/><line x1="12" x2="12" y1="17" y2="21"/>',
  laptop: '<path d="M18 5a2 2 0 0 1 2 2v8.526a2 2 0 0 0 .212.897l1.068 2.127a1 1 0 0 1-.9 1.45H3.62a1 1 0 0 1-.9-1.45l1.068-2.127A2 2 0 0 0 4 15.526V7a2 2 0 0 1 2-2z"/><path d="M20.054 15.987H3.946"/>',
  server: '<rect width="20" height="8" x="2" y="2" rx="2" ry="2"/><rect width="20" height="8" x="2" y="14" rx="2" ry="2"/><line x1="6" x2="6.01" y1="6" y2="6"/><line x1="6" x2="6.01" y1="18" y2="18"/>',
  pin: '<g transform="rotate(45 12 12)"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></g>',
  groups: '<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/><rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>',
};

// An option's mark before its text: its icon (data-icon) or its label
// colour (data-color: a ui label colour, e.g. "teal"), or nothing.
function mark(option) {
  if (!option) return null;
  const icon = option.dataset.icon;
  if (icon && ICON[icon]) return svg(icon, 14, "el-opt-ic");
  const color = option.dataset.color;
  if (color && /^[a-z]+$/.test(color)) {
    const dot = document.createElement("span");
    dot.className = `el-dot el-cb-swatch el-tc-${color}`;
    dot.setAttribute("aria-hidden", "true");
    return dot;
  }
  return null;
}
const NS = "http://www.w3.org/2000/svg";
let serial = 0;
let current = null; // the open list: { select, button, pop, input, list, rows, active }

// The stroke that draws Stripe's line weight at `size` px (ui/icons.py stroke_for): 1.25 px up to 16 px,
// then 1.8 at 20 and 1.75 from 24.
function strokeFor(size) {
  if (size <= 16) return +(30 / size).toFixed(3);
  if (size <= 20) return +(1.875 - 0.075 * (size - 16) / 4).toFixed(3);
  return size <= 24 ? +(1.8 - 0.05 * (size - 20) / 4).toFixed(3) : 1.75;
}

function svg(name, size, css) {
  const el = document.createElementNS(NS, "svg");
  for (const [key, value] of Object.entries({
    width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor",
    "stroke-width": strokeFor(size), "stroke-linecap": "round",
    "stroke-linejoin": "round", "aria-hidden": "true",
  })) el.setAttribute(key, String(value));
  if (css) el.setAttribute("class", css);
  el.innerHTML = ICON[name]; // our own constant paths
  return el;
}

function words() {
  const data = document.body.dataset;
  return {
    search: data.comboSearch || "Search",
    empty: data.comboEmpty || "No matches",
    none: data.comboNone || "None",
    choose: data.comboChoose || "Choose…",
    many: data.comboMany || "{count} selected",
  };
}

// A blank option's words: its own text unless it is Django's dashes.
function blankText(option) {
  const text = option.text.trim();
  return !text || /^(-+|-.*-)$/.test(text) ? words().none : text;
}

function label(select) {
  const chosen = [...select.selectedOptions].filter((o) => o.value !== "");
  if (!select.multiple) {
    const one = select.selectedOptions[0];
    // Django's "---------" and "- Select an option -" are no value: the placeholder.
    if (!one || (one.value === "" && /^(-*|-.*-)$/.test(one.text.trim()))) return null;
    return one.text.trim();
  }
  if (!chosen.length) return null;
  if (chosen.length <= 2) return chosen.map((o) => o.text.trim()).join(", ");
  return words().many.replace("{count}", String(chosen.length));
}

function render(select, button) {
  button.querySelector(":scope > .el-opt-ic, :scope > .el-cb-swatch")?.remove();
  const chosen = !select.multiple && select.value !== "" ? mark(select.selectedOptions[0]) : null;
  if (chosen) button.prepend(chosen);
  const value = button.querySelector(".el-cb-val");
  const text = label(select);
  value.textContent = text ?? (select.dataset.placeholder || words().choose);
  value.classList.toggle("el-cb-ph", text === null || (select.value === "" && !select.multiple));
  button.disabled = select.disabled;
}

function close(refocus) {
  if (!current) return;
  const { button, pop } = current;
  pop.remove();
  button.setAttribute("aria-expanded", "false");
  document.removeEventListener("pointerdown", outside, true);
  window.removeEventListener("scroll", place, true);
  window.removeEventListener("resize", closeQuiet);
  current = null;
  if (refocus) button.focus({ preventScroll: true });
}
const closeQuiet = () => close(false);

function outside(event) {
  if (!current) return;
  if (current.pop.contains(event.target) || current.button.contains(event.target)) return;
  close(false);
}

function place() {
  if (!current) return;
  const { button, pop } = current;
  const box = button.getBoundingClientRect();
  const width = Math.min(Math.max(box.width, 240), window.innerWidth - 32);
  pop.style.width = `${width}px`;
  const left = Math.max(16, Math.min(box.left, window.innerWidth - width - 16));
  let top = box.bottom + 4;
  if (top + pop.offsetHeight > window.innerHeight - 8 && box.top - pop.offsetHeight - 6 > 8) {
    top = box.top - pop.offsetHeight - 6;
  }
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
}

// The options as rows: optgroups give heads; the blank option of a single
// select is a row ("None") only when the field may be empty.
function rowsOf(select) {
  const rows = [];
  for (const node of select.children) {
    const group = node.tagName === "OPTGROUP" ? node : null;
    const options = group ? [...group.children] : [node];
    if (group) rows.push({ head: group.label });
    for (const option of options) {
      if (option.tagName !== "OPTION") continue;
      if (option.value === "" && (select.multiple || select.required)) continue;
      rows.push({ option, text: option.value === "" ? blankText(option) : option.text.trim() });
    }
  }
  return rows;
}

function draw() {
  const { select, list, input } = current;
  const term = input.value.trim().toLowerCase();
  list.replaceChildren();
  current.rows = [];
  let head = null;
  for (const row of rowsOf(select)) {
    if (row.head !== undefined) {
      head = document.createElement("div");
      head.className = "el-pop-head";
      head.setAttribute("role", "presentation");
      head.textContent = row.head;
      continue;
    }
    const sub = row.option.dataset.sub || "";
    if (term && !`${row.text} ${sub}`.toLowerCase().includes(term)) continue;
    if (head) {
      list.append(head);
      head = null;
    }
    const item = document.createElement("div");
    item.className = "el-pop-opt";
    item.id = `${list.id}-${current.rows.length}`;
    item.setAttribute("role", "option");
    item.setAttribute("aria-selected", "false");
    item.setAttribute("aria-checked", String(row.option.selected));
    if (row.option.disabled) item.setAttribute("aria-disabled", "true");
    const main = document.createElement("span");
    main.className = "el-opt-main";
    const text = document.createElement("span");
    text.textContent = row.text;
    main.append(text);
    if (sub) {
      const small = document.createElement("span");
      small.className = "el-opt-sub";
      small.textContent = sub;
      main.append(small);
    }
    const own = mark(row.option);
    if (own) item.append(own);
    item.append(main, svg("check", 14, "el-tick"));
    item.addEventListener("pointerdown", (event) => event.preventDefault()); // keep focus in the search
    item.addEventListener("click", () => pick(rowIndex(item)));
    item.addEventListener("pointermove", () => activate(rowIndex(item), false));
    list.append(item);
    current.rows.push({ option: row.option, item });
  }
  const quick = quickAdd(select, input.value.trim());
  if (quick) {
    list.prepend(quick.item);
    current.rows.unshift(quick);
    current.rows.forEach((row, at) => { row.item.id = `${list.id}-${at}`; });
  }
  if (!current.rows.length) {
    const empty = document.createElement("div");
    empty.className = "el-pop-empty";
    empty.textContent = words().empty;
    list.append(empty);
  }
  const chosen = current.rows.findIndex((row) => row.option?.selected);
  // "+ Add …" is first but not picked by Enter while a match is there (Stripe's customer picker).
  const firstMatch = current.rows.findIndex((row) => row.option);
  activate(term ? (firstMatch < 0 ? 0 : firstMatch) : chosen < 0 ? 0 : chosen, true);
}

/* "+ Add “<typed>”": a row that opens the related admin's add form in the dialog. */
function quickAdd(select, typed) {
  const url = select.dataset.quickAdd;
  if (!url || !typed || select.closest("[data-ui-host='dialog']")) return null;
  const item = document.createElement("div");
  item.className = "el-pop-opt el-pop-quick";
  item.setAttribute("role", "option");
  item.setAttribute("aria-selected", "false");
  const main = document.createElement("span");
  main.className = "el-opt-main";
  const text = document.createElement("span");
  text.textContent = (select.dataset.quickAddWords || "Add “{typed}”").replace("{typed}", typed);
  main.append(text);
  item.append(svg("plus", 14, "el-opt-ic"), main);
  item.addEventListener("pointerdown", (event) => event.preventDefault());
  item.addEventListener("click", () => pick(rowIndex(item)));
  item.addEventListener("pointermove", () => activate(rowIndex(item), false));
  return { item, quick: { url, typed } };
}

function rowIndex(item) {
  return current ? current.rows.findIndex((row) => row.item === item) : -1;
}

function activate(index, scroll) {
  const { rows, input } = current;
  if (!rows.length) {
    input.removeAttribute("aria-activedescendant");
    return;
  }
  current.active = (index + rows.length) % rows.length;
  rows.forEach((row, at) => row.item.setAttribute("aria-selected", String(at === current.active)));
  const item = rows[current.active].item;
  input.setAttribute("aria-activedescendant", item.id);
  if (scroll) item.scrollIntoView({ block: "nearest" });
}

function pick(index) {
  const { select, button } = current;
  const row = current.rows[index];
  if (row?.quick) {
    const { url, typed } = row.quick;
    close(false);
    const join = url.includes("?") ? "&" : "?";
    openContainer("dialog", `${url}${join}_quick=${encodeURIComponent(typed)}`, { opener: button, title: select.dataset.quickAddTitle });
    return;
  }
  if (!row || row.option.disabled) return;
  if (select.multiple) {
    row.option.selected = !row.option.selected;
    row.item.setAttribute("aria-checked", String(row.option.selected));
  } else {
    select.value = row.option.value;
  }
  select.dispatchEvent(new Event("input", { bubbles: true }));
  select.dispatchEvent(new Event("change", { bubbles: true }));
  render(select, button);
  if (!select.multiple) close(true);
}

function open(select, button, typed) {
  if (current) close(false);
  const pop = document.createElement("div");
  pop.className = "el-pop el-combo-pop";
  const search = document.createElement("label");
  search.className = "el-pop-search";
  const input = document.createElement("input");
  input.type = "search";
  input.autocomplete = "off";
  input.spellcheck = false;
  input.placeholder = words().search;
  input.setAttribute("aria-label", words().search);
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-expanded", "true");
  input.setAttribute("aria-autocomplete", "list");
  input.value = typed || "";
  search.append(svg("search", 14), input);
  const list = document.createElement("div");
  list.className = "el-pop-list";
  list.id = `${button.id}-list`;
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-labelledby", button.getAttribute("aria-labelledby") || button.id);
  if (select.multiple) list.setAttribute("aria-multiselectable", "true");
  input.setAttribute("aria-controls", list.id);
  pop.append(search, list);
  // Next to the button: inside the same dialog (focus traps keep working).
  button.after(pop);
  current = { select, button, pop, input, list, rows: [], active: 0 };
  button.setAttribute("aria-expanded", "true");
  draw();
  place();
  input.focus({ preventScroll: true });
  input.addEventListener("input", () => {
    draw();
    place();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      activate(current.active + (event.key === "ArrowDown" ? 1 : -1), true);
    } else if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      activate(event.key === "Home" ? 0 : -1, true);
    } else if (event.key === "Enter") {
      event.preventDefault();
      pick(current.active);
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation(); // the dialog around stays open
      close(true);
    } else if (event.key === "Tab") {
      close(false);
    }
  });
  document.addEventListener("pointerdown", outside, true);
  window.addEventListener("scroll", place, true);
  window.addEventListener("resize", closeQuiet);
}

/* The select keeps the value; the button stands in for it. */
function hideSource(select) {
  select.dataset.comboReady = "";
  select.classList.add("el-combo-src");
  select.tabIndex = -1;
  select.setAttribute("aria-hidden", "true");
}

/* htmx settles a swap by putting the new content's own attributes back on
 * elements whose id was there before (e.g. a step's form swapped again): its
 * class comes back without el-combo-src, so the select would show again
 * next to its button. */
function resettle(root) {
  if (root.nodeType !== 1) return;
  root.querySelectorAll("select").forEach((select) => {
    const button = select.nextElementSibling;
    if (button && button.classList.contains("el-cb")) {
      if (!select.classList.contains("el-combo-src")) hideSource(select);
    } else if (!("comboReady" in select.dataset)) upgrade(select);
  });
}

function upgrade(select) {
  if (select.matches(SKIP) || (select.name || "").includes("__prefix__")) return;
  if (select.closest("template, .empty-form")) return;
  select.dataset.comboReady = "";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "el-cb";
  button.id = select.id ? `${select.id}-combo` : `ui-combo-${++serial}`;
  button.setAttribute("aria-haspopup", "listbox");
  button.setAttribute("aria-expanded", "false");
  const value = document.createElement("span");
  value.className = "el-cb-val";
  value.id = `${button.id}-value`;
  button.append(value, svg("updown", 14));
  // The select's labels now label the button (a click on one focuses it);
  // its name is the label, then its value.
  const names = [];
  for (const own of [...(select.labels || [])]) {
    if (!own.id) own.id = `${button.id}-label-${names.length}`;
    own.htmlFor = button.id;
    own.addEventListener("click", (event) => {
      event.preventDefault(); // focus, as a select's label does; don't open
      button.focus();
    });
    names.push(own.id);
  }
  if (names.length) button.setAttribute("aria-labelledby", [...names, value.id].join(" "));
  else if (select.getAttribute("aria-label")) button.setAttribute("aria-label", select.getAttribute("aria-label"));
  else button.setAttribute("aria-labelledby", value.id);
  // Focus already on the select (x-scroll-focus may run first) moves to the
  // button; the select is only hidden from sight, so focus would stay on it
  // where nobody sees it.
  const hadFocus = document.activeElement === select;
  hideSource(select);
  // Unfold's own arrow next to its select.
  select.parentElement?.querySelectorAll(":scope > .material-symbols-outlined").forEach((icon) => {
    icon.classList.add("el-combo-hide");
  });
  select.after(button);
  if (hadFocus) button.focus({ preventScroll: true });
  render(select, button);
  select.addEventListener("change", () => render(select, button));
  // Focus given to the select (a card's Edit, x-scroll-focus) goes on to the
  // button where it is: whoever focused decides about scrolling.
  select.addEventListener("focus", () => button.focus({ preventScroll: true }));
  new MutationObserver(() => render(select, button)).observe(select, {
    childList: true, subtree: true, attributes: true, attributeFilter: ["disabled", "selected"],
  });
  button.addEventListener("click", () => {
    if (current && current.button === button) close(true);
    else open(select, button);
  });
  // A record added from "+ Add …" (containers.js): it joins the choices, selected.
  button.addEventListener("ui-created", (event) => {
    const { value, label } = event.detail || {};
    if (value === undefined) return;
    let option = [...select.options].find((o) => o.value === String(value));
    if (!option) {
      option = new Option(label || String(value), String(value));
      select.append(option);
    }
    if (select.multiple) option.selected = true;
    else select.value = String(value);
    select.dispatchEvent(new Event("input", { bubbles: true }));
    select.dispatchEvent(new Event("change", { bubbles: true }));
    render(select, button);
  });
  button.addEventListener("keydown", (event) => {
    if (["ArrowDown", "ArrowUp"].includes(event.key)) {
      event.preventDefault();
      open(select, button);
    } else if (event.key.length === 1 && event.key !== " " && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault();
      open(select, button, event.key);
    }
  });
}

function scan(root) {
  if (root.nodeType !== 1) return;
  if (root.tagName === "SELECT") upgrade(root);
  else root.querySelectorAll("select").forEach(upgrade);
}

export function initCombo() {
  const start = () => {
    scan(document.body);
    new MutationObserver((changes) => {
      for (const change of changes) change.addedNodes.forEach(scan);
    }).observe(document.body, { childList: true, subtree: true });
    document.body.addEventListener("htmx:afterSettle", (event) => resettle(event.target));
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
}
