/* Inlines inside a container's form (ui/forms/inline_rows.html, inline_table.html; ui/containers.py): the rows of a
 * Django inline formset, edited without leaving the drawer.
 *
 * Summary rows: Edit (or a click on the row) and "+ Add another <name>" swap the form to that row's own form (the
 * "sub" view: the header and a heading say "Add price" / "Edit price", the footer has Back and Next). Next checks the
 * row's fields here (required ones, and the browser's own checks: a number, a length) with the same error anatomy,
 * then returns with the row's summary written from its fields; Back returns and puts the row back as it was (a new
 * row goes). Duplicate adds a copy at once; Delete ticks a saved row's DELETE box ("Removed · Undo") and takes a new
 * row out, renumbering the new ones after it. Delete is unavailable at the inline's min_num (its reason in a
 * tooltip), "+ Add" at its max_num. Everything posts with the form as Django's formset (TOTAL_FORMS kept); Django
 * validates it on the final submit, and a row that comes back with errors opens (data-inline-open).
 * Editable tables (ui_inline_table): "+ Add" appends a row from the empty form, ✕ removes one as above. A new row
 * sends Django's "formset:added" (its own form, else the row), so the widget scripts set up its fields. */
const CONTROLS = "input:not([type=hidden]), select, textarea";
// "input": a rich-text editor names its hidden input (<trix-editor input="wysiwyg-prices-0-nickname">).
const RETAG = ["name", "id", "for", "aria-describedby", "input", "data-inline-row", "data-inline-panel"];
const editing = new WeakMap(); // form -> { row, values, fresh }

function escape(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/* Renames a form's prefix index in every attribute that carries it (prices-3 -> prices-2, __prefix__ -> 4). */
function retag(root, prefix, from, to) {
  const pattern = new RegExp(`${escape(prefix)}-${escape(String(from))}(?=-|_|\\s|$)`, "g");
  for (const node of [root, ...root.querySelectorAll("*")]) {
    for (const name of RETAG) {
      const value = node.getAttribute?.(name);
      if (value && value.includes(`${prefix}-${from}`)) node.setAttribute(name, value.replace(pattern, `${prefix}-${to}`));
    }
  }
}

function indexOf(section, prefixed) {
  return Number(prefixed.slice(section.dataset.inline.length + 1));
}

function total(section) {
  return section.querySelector(`input[name="${section.dataset.inline}-TOTAL_FORMS"]`);
}

function initial(section) {
  return Number(section.querySelector(`input[name="${section.dataset.inline}-INITIAL_FORMS"]`)?.value || 0);
}

function rootOf(node) {
  return node.closest("form");
}

function panelOf(root, prefixed) {
  return root.querySelector(`[data-inline-panel="${prefixed}"]`);
}

function rowOf(section, prefixed) {
  return section.querySelector(`[data-inline-row="${prefixed}"]`);
}

function live(section) {
  return [...section.querySelectorAll("[data-inline-row]")].filter((row) => !row.hasAttribute("data-deleted"));
}

function markDirty(root) {
  const data = window.Alpine?.$data?.(root);
  if (data && "forced" in data && typeof data.check === "function") {
    data.forced = true;
    data.check();
  }
}

/* The counts' consequences: "+ Add" stops at max_num, Delete at min_num (with its reason). */
function counted(section) {
  const rows = live(section);
  section.dataset.count = String(rows.length);
  const max = Number(section.dataset.max || 1000);
  const min = Number(section.dataset.min || 0);
  const add = section.querySelector(":scope > [data-inline-act='add']");
  if (add) add.hidden = rows.length >= max;
  for (const button of section.querySelectorAll("[data-inline-act='remove']")) {
    const blocked = rows.length <= min && !button.closest("[data-deleted]");
    button.toggleAttribute("aria-disabled", blocked);
    if (blocked) button.dataset.tip = section.dataset.minReason || "";
    else delete button.dataset.tip;
  }
}

function valueOf(field) {
  if (field.type === "checkbox" || field.type === "radio") return field.checked;
  if (field.multiple) return [...field.selectedOptions].map((o) => o.value);
  return field.value;
}

function setValue(field, value) {
  if (field.type === "checkbox" || field.type === "radio") field.checked = value;
  else if (field.multiple) [...field.options].forEach((o) => { o.selected = value.includes(o.value); });
  else if (field.type !== "file") field.value = value;
  field.dispatchEvent(new Event("change", { bubbles: true }));
}

/* A rich-text field (widgets/rich_text.py) keeps its value in a hidden input its editor writes to: set both, the
 * editor loading the HTML as Trix does (its own model, never innerHTML). */
function setRichText(editor, value) {
  if (!editor.inputElement) return;
  editor.inputElement.value = value;
  editor.value = value;
}

/* The copy's rich-text fields take the original's values. */
function copyRichText(source, target) {
  const fieldName = (editor) => editor.inputElement?.name.split("-").pop();
  for (const editor of target.querySelectorAll("trix-editor")) {
    const original = [...source.querySelectorAll("trix-editor")].find((e) => fieldName(e) === fieldName(editor));
    if (original) setRichText(editor, original.value);
  }
}

/* A row's values when its form opened, for Back: its controls' and its rich-text fields'. */
function snapshot(panel) {
  return {
    fields: [...panel.querySelectorAll(CONTROLS)].map((field) => [field, valueOf(field)]),
    richText: [...panel.querySelectorAll("trix-editor")].map((editor) => [editor, editor.value]),
  };
}

function restore(values) {
  values.fields.forEach(([field, value]) => { if (valueOf(field) !== value) setValue(field, value); });
  values.richText.forEach(([editor, value]) => { if (editor.value !== value) setRichText(editor, value); });
}

/* A rich-text field in words: the text of its editor's document (Trix's model, not the stored HTML), cut like
 * ui/containers.py cuts it on the server (RICH_TEXT_SUMMARY_CHARS). */
const RICH_TEXT_SUMMARY_CHARS = 80;

function richTextShown(editor) {
  const text = (editor.editor?.getDocument().toString() ?? editor.textContent).replace(/\uFFFC/g, " ");
  const words = text.split(/\s+/).filter(Boolean).join(" ");
  return words.length > RICH_TEXT_SUMMARY_CHARS ? `${words.slice(0, RICH_TEXT_SUMMARY_CHARS - 1)}…` : words;
}

/* A field's value in words: a choice's label, a box's label when ticked, the text. */
function shown(panel, name) {
  const fields = [...panel.querySelectorAll(`[name$="-${CSS.escape(name)}"]`)].filter((f) => f.name.split("-").pop() === name);
  const field = fields.find((f) => f.type !== "radio" || f.checked) || null;
  if (!field) return "";
  if (field.tagName === "SELECT") return field.value === "" ? "" : field.selectedOptions[0]?.text.trim() || "";
  if (field.type === "checkbox") return field.checked ? field.labels?.[0]?.textContent.trim() || "" : "";
  if (field.type === "radio") return field.labels?.[0]?.textContent.trim() || field.value;
  const editor = field.type === "hidden" && panel.querySelector(`trix-editor[input="${CSS.escape(field.id)}"]`);
  if (editor) return richTextShown(editor);
  return field.value.trim();
}

function summarize(section, row, panel) {
  let groups = [];
  try {
    groups = JSON.parse(section.dataset.summary || "[]");
  } catch (error) {
    groups = [];
  }
  const parts = groups.map((names) => names.map((name) => shown(panel, name)).filter(Boolean).join(" "));
  row.querySelector("[data-inline-title]").textContent = parts[0] || "—";
  row.querySelector("[data-inline-sub-line]").textContent = parts.slice(1).filter(Boolean).join(" · ");
  row.removeAttribute("data-bad");
}

function view(root, sub) {
  root.querySelector("[data-ui-view='main']")?.toggleAttribute("hidden", sub);
  root.querySelector("[data-ui-view='sub']")?.toggleAttribute("hidden", !sub);
  root.querySelectorAll("[data-inline-main]").forEach((el) => { el.hidden = sub; });
  root.querySelectorAll("[data-inline-sub]").forEach((el) => { el.hidden = !sub; });
  root.querySelector(".el-c-body")?.scrollTo?.({ top: 0 });
}

function title(root, text) {
  const heading = root.querySelector("[data-ui-title]");
  if (heading) {
    heading.dataset.mainTitle ??= heading.textContent;
    heading.textContent = text ?? heading.dataset.mainTitle;
  }
  const sub = root.querySelector("[data-inline-heading]");
  if (sub) sub.textContent = text || "";
}

function open(section, prefixed, fresh) {
  const root = rootOf(section);
  const panel = panelOf(root, prefixed);
  if (!root || !panel) return;
  root.querySelectorAll("[data-inline-panel]").forEach((other) => { other.hidden = other !== panel; });
  editing.set(root, { section, prefixed, values: snapshot(panel), fresh });
  view(root, true);
  title(root, fresh ? section.dataset.addTitle : section.dataset.editTitle);
  const first = [...panel.querySelectorAll(".el-field-bad :is(input, select, textarea, button.el-cb), " + CONTROLS)]
    .find((field) => field.checkVisibility());
  first?.focus({ preventScroll: true });
}

function close(root, state) {
  editing.delete(root);
  view(root, false);
  title(root, null);
  const row = state.section.querySelector(`[data-inline-row="${state.prefixed}"] [data-inline-act='edit']`);
  if (row) row.focus({ preventScroll: true });
  else state.section.querySelector("[data-inline-act='add']")?.focus({ preventScroll: true });
}

/* A new form from the inline's empty form: its row (and its own form, for summary rows), the next index. */
function append(section) {
  const template = section.querySelector("template[data-inline-template]");
  const count = total(section);
  if (!template || !count) return null;
  const index = Number(count.value);
  const copy = template.content.cloneNode(true);
  const prefix = section.dataset.inline;
  for (const node of copy.children) retag(node, prefix, "__prefix__", index);
  const row = copy.querySelector("[data-inline-row]");
  const panel = copy.querySelector("[data-inline-panel]");
  section.querySelector("[data-inline-rows]").append(row);
  if (panel) rootOf(section).querySelector(`[data-inline-panels="${prefix}"]`)?.append(panel);
  count.value = String(index + 1);
  counted(section);
  // Its widgets set themselves up, as in a row Django's admin adds (select2, a markdown editor, ...).
  (panel || row).dispatchEvent(new CustomEvent("formset:added", { bubbles: true, detail: { formsetName: prefix } }));
  return `${prefix}-${index}`;
}

/* A new row taken out: the new rows after it move up one index (Django reads 0..TOTAL_FORMS-1). */
function drop(section, prefixed) {
  const root = rootOf(section);
  const prefix = section.dataset.inline;
  const gone = indexOf(section, prefixed);
  rowOf(section, prefixed)?.remove();
  panelOf(root, prefixed)?.remove();
  const count = total(section);
  const last = Number(count.value) - 1;
  for (let at = gone + 1; at <= last; at += 1) {
    const row = rowOf(section, `${prefix}-${at}`);
    const panel = panelOf(root, `${prefix}-${at}`);
    if (row) retag(row, prefix, at, at - 1);
    if (panel) retag(panel, prefix, at, at - 1);
  }
  count.value = String(last);
  counted(section);
}

function check(panel) {
  let first = null;
  for (const field of panel.querySelectorAll(CONTROLS)) {
    if (!field.checkVisibility() && !field.classList.contains("el-combo-src")) continue;
    const wrap = field.closest(".el-field");
    const required = wrap?.hasAttribute("data-ui-required");
    const empty = field.type === "checkbox" ? false : field.type === "radio"
      ? !panel.querySelector(`[name="${CSS.escape(field.name)}"]:checked`) : !String(field.value).trim();
    const label = (wrap?.querySelector(".el-ff-label, label")?.textContent || "").replace(/\s*\(.*\)\s*$/, "").trim();
    let message = "";
    if (required && empty) {
      const words = panel.closest("[data-required-words]")?.dataset.requiredWords || "%(label)s is required.";
      message = words.replace("%(label)s", label);
    } else if (!field.checkValidity()) message = field.validationMessage;
    const note = wrap?.querySelector("[data-ui-error]");
    if (message && wrap) {
      wrap.classList.add("el-field-bad");
      field.setAttribute("aria-invalid", "true");
      if (note) {
        note.hidden = false;
        note.querySelector("[data-ui-error-text]").textContent = message;
        const described = new Set((field.getAttribute("aria-describedby") || "").split(" ").filter(Boolean));
        described.add(note.id);
        field.setAttribute("aria-describedby", [...described].join(" "));
      }
      first ||= field.classList.contains("el-combo-src") ? field.nextElementSibling : field;
    }
  }
  if (first) first.focus();
  return !first;
}

const ACTS = {
  edit(section, row) {
    open(section, row.dataset.inlineRow, false);
  },
  add(section) {
    const prefixed = append(section);
    if (prefixed && !section.hasAttribute("data-table")) open(section, prefixed, true);
    else if (prefixed) rowOf(section, prefixed)?.querySelector(CONTROLS)?.focus();
    markDirty(rootOf(section));
  },
  duplicate(section, row) {
    const root = rootOf(section);
    const source = panelOf(root, row.dataset.inlineRow);
    const prefixed = append(section);
    if (!prefixed || !source) return;
    const target = panelOf(root, prefixed);
    for (const field of source.querySelectorAll(CONTROLS)) {
      const name = field.name.split("-").pop();
      if (!name || ["id", "DELETE"].includes(name)) continue;
      const twin = [...target.querySelectorAll(CONTROLS)].find((f) => f.name.split("-").pop() === name && (f.type !== "radio" || f.value === field.value));
      if (twin) setValue(twin, valueOf(field));
    }
    copyRichText(source, target);
    summarize(section, rowOf(section, prefixed), target);
    markDirty(root);
  },
  remove(section, row, button) {
    if (button?.hasAttribute("aria-disabled")) return;
    const root = rootOf(section);
    const prefixed = row.dataset.inlineRow;
    if (indexOf(section, prefixed) < initial(section)) {
      const box = (panelOf(root, prefixed) || row).querySelector(`[name="${prefixed}-DELETE"]`);
      if (box) box.checked = true;
      row.setAttribute("data-deleted", "");
      counted(section);
      row.querySelector("[data-inline-act='undo']")?.focus();
    } else {
      drop(section, prefixed);
      section.querySelector("[data-inline-act='add']")?.focus();
    }
    markDirty(root);
  },
  undo(section, row) {
    const root = rootOf(section);
    const box = (panelOf(root, row.dataset.inlineRow) || row).querySelector(`[name="${row.dataset.inlineRow}-DELETE"]`);
    if (box) box.checked = false;
    row.removeAttribute("data-deleted");
    counted(section);
    row.querySelector("[data-inline-act='edit']")?.focus();
  },
};

function onClick(event) {
  const button = event.target.closest?.("[data-inline-act]");
  if (!button) return;
  const root = rootOf(button);
  if (!root) return;
  const act = button.dataset.inlineAct;
  if (act === "back" || act === "next") {
    const state = editing.get(root);
    if (!state) return;
    const panel = panelOf(root, state.prefixed);
    if (act === "next") {
      if (!check(panel)) return;
      summarize(state.section, rowOf(state.section, state.prefixed), panel);
      markDirty(root);
    } else if (state.fresh) {
      drop(state.section, state.prefixed);
    } else {
      restore(state.values);
    }
    close(root, state);
    return;
  }
  const row = button.closest("[data-inline-row]");
  // A row's "…" lives in its row; the template's copy (a new row) too.
  const section = (row || button).closest("[data-inline]");
  if (!section || !ACTS[act]) return;
  event.preventDefault();
  ACTS[act](section, row, button);
}

/* A form that came back with errors only in an inline row opens that row's own form. */
function openMarked(scope) {
  const marked = scope?.querySelector?.("[data-inline-open]"); // (Back settles with no target)
  const prefixed = marked?.dataset.inlineOpen;
  if (!prefixed) return;
  const row = document.querySelector(`[data-inline-row="${CSS.escape(prefixed)}"]`);
  const section = row?.closest("[data-inline]");
  if (section) requestAnimationFrame(() => open(section, prefixed, false));
}

export function initContainerInlines() {
  document.addEventListener("click", onClick);
  document.addEventListener("htmx:afterSettle", (event) => {
    event.detail.target?.querySelectorAll?.("[data-inline]").forEach(counted);
    openMarked(event.detail.target);
  });
  const start = () => {
    document.querySelectorAll("[data-inline]").forEach(counted);
    openMarked(document);
  };
  if (document.readyState === "complete") start();
  else document.addEventListener("DOMContentLoaded", start, { once: true });
}
