/* Structured inputs (ui/structured_input.py, ui/widgets/structured_input.html).
 * The textarea in each [data-structured] container is the real field: what the
 * form submits and what works without JavaScript. This builds a fitting editor
 * from the container's data (a list with add / remove rows, or a name / value
 * table) and writes every change back into the textarea; a "Form / JSON" (or
 * "Form / Text") switch shows the textarea itself. The server validates
 * everything as before: the check here only explains early.
 * Mounted on load and on every piece of HTML htmx swaps in (edit cards). */

function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "text") node.textContent = value;
    else if (key === "className") node.className = value;
    else if (value !== undefined && value !== null) node.setAttribute(key, value);
  }
  for (const child of children) if (child) node.appendChild(child);
  return node;
}

function fill(text, values) {
  return text.replace(/%\((\w+)\)s/g, (_, name) => String(values[name]));
}

function parse(text, format) {
  if (format === "lines") return { value: text.split("\n").map((s) => s.trim()).filter(Boolean) };
  if (format === "comma") return { value: text.split(",").map((s) => s.trim()).filter(Boolean) };
  if (!text.trim()) return { value: null };
  try {
    return { value: JSON.parse(text) };
  } catch (error) {
    return { error: error.message };
  }
}

function serialize(value, format) {
  if (format === "lines") return (value || []).join("\n");
  if (format === "comma") return (value || []).join(", ");
  return JSON.stringify(value, null, 2);
}

function shown(value) {
  return typeof value === "string" ? value : JSON.stringify(value);
}

function button(text, extra = {}) {
  return el("button", { type: "button", className: "el-btn el-btn-sm", text, ...extra });
}

function listEditor(id, items, onChange, T, options) {
  const box = el("div", { className: "el-si-items" });
  const values = (items || []).map(shown);
  const render = () => {
    box.textContent = "";
    if (!values.length) box.appendChild(el("p", { className: "el-hint", text: T.empty_list }));
    values.forEach((item, index) => {
      const input = options.multiline
        ? el("textarea", { id: `${id}-${index}`, className: "el-textarea", rows: "2", spellcheck: "false" })
        : el("input", { id: `${id}-${index}`, type: "text", className: "el-input", spellcheck: "false", autocomplete: "off" });
      input.value = item;
      input.setAttribute("aria-label", `${options.label || T.value} ${index + 1}`);
      input.addEventListener("input", () => {
        values[index] = input.value;
        onChange(values.slice());
      });
      const remove = button(T.remove, { "aria-label": `${T.remove} ${index + 1}` });
      remove.addEventListener("click", () => {
        values.splice(index, 1);
        onChange(values.slice());
        render();
      });
      box.appendChild(el("div", { className: "el-si-item" }, [input, remove]));
    });
    const add = button(T.add);
    add.addEventListener("click", () => {
      values.push("");
      onChange(values.slice());
      render();
      document.getElementById(`${id}-${values.length - 1}`)?.focus();
    });
    box.appendChild(el("div", { className: "el-si-actions" }, [add]));
  };
  render();
  return box;
}

function mapEditor(id, value, onChange, T) {
  const rows = Object.entries(value && typeof value === "object" && !Array.isArray(value) ? value : {}).map(
    ([key, val]) => [key, shown(val)],
  );
  const box = el("div", { className: "el-si-items" });
  const emit = () => {
    const out = {};
    for (const [key, val] of rows) if (key.trim()) out[key.trim()] = val;
    onChange(out);
  };
  const render = () => {
    box.textContent = "";
    if (!rows.length) box.appendChild(el("p", { className: "el-hint", text: T.empty_list }));
    rows.forEach((row, index) => {
      const key = el("input", { id: `${id}-${index}`, type: "text", className: "el-input el-mono", spellcheck: "false", autocomplete: "off", "aria-label": `${T.key} ${index + 1}` });
      const val = el("input", { type: "text", className: "el-input", spellcheck: "false", autocomplete: "off", "aria-label": `${T.value} ${index + 1}` });
      key.value = row[0];
      val.value = row[1];
      key.addEventListener("input", () => {
        row[0] = key.value;
        emit();
      });
      val.addEventListener("input", () => {
        row[1] = val.value;
        emit();
      });
      const remove = button(T.remove, { "aria-label": `${T.remove} ${index + 1}` });
      remove.addEventListener("click", () => {
        rows.splice(index, 1);
        emit();
        render();
      });
      box.appendChild(el("div", { className: "el-si-item el-si-pair" }, [key, val, remove]));
    });
    const add = button(T.add);
    add.addEventListener("click", () => {
      rows.push(["", ""]);
      render();
      document.getElementById(`${id}-${rows.length - 1}`)?.focus();
    });
    box.appendChild(el("div", { className: "el-si-actions" }, [add]));
  };
  render();
  return box;
}

function mount(container) {
  const textarea = container.querySelector("textarea");
  if (!textarea || container.dataset.mounted) return;
  let data;
  try {
    data = JSON.parse(container.dataset.structured || "");
  } catch {
    return; // no editor: the textarea alone still works
  }
  container.dataset.mounted = "1";
  const T = data.texts || {};
  const options = data.options || {};
  const base = textarea.id || textarea.name;
  const formButton = el("button", { type: "button", text: T.form, "aria-pressed": "true" });
  const textButton = el("button", { type: "button", text: data.format === "json" ? T.json : T.text, "aria-pressed": "false" });
  const toolbar = el("div", { className: "el-si-modes", role: "group", "aria-label": T.how }, [formButton, textButton]);
  const parseError = el("p", { className: "el-si-error", id: `${base}-parse`, "aria-live": "polite" });
  const area = el("div", { className: "el-si-area" });
  textarea.setAttribute("aria-describedby", `${base}-parse`);
  container.insertBefore(toolbar, textarea);
  container.insertBefore(area, textarea);
  container.appendChild(parseError);

  const write = (value) => {
    textarea.value = serialize(value, data.format);
    textarea.dispatchEvent(new Event("input", { bubbles: true })); // the page's "unsaved changes" watch sees it
  };
  const check = () => {
    const parsed = parse(textarea.value, data.format);
    if (parsed.error) {
      parseError.textContent = fill(T.invalid_json || "%(error)s", { error: parsed.error });
      textarea.setAttribute("aria-invalid", "true");
      return null;
    }
    parseError.textContent = "";
    textarea.removeAttribute("aria-invalid");
    return parsed;
  };
  const build = () => {
    const parsed = check();
    if (!parsed) return false;
    area.textContent = "";
    if (data.kind === "list") {
      area.appendChild(listEditor(`${base}-item`, Array.isArray(parsed.value) ? parsed.value : [], write, T, options));
    } else if (data.kind === "map") {
      area.appendChild(mapEditor(`${base}-entry`, parsed.value, write, T));
    } else {
      return false;
    }
    return true;
  };
  const useForm = () => {
    if (!build()) {
      parseError.textContent = T.fix_json_first || parseError.textContent;
      return;
    }
    area.hidden = false;
    textarea.hidden = true;
    formButton.setAttribute("aria-pressed", "true");
    textButton.setAttribute("aria-pressed", "false");
  };
  const useText = () => {
    area.hidden = true;
    textarea.hidden = false;
    formButton.setAttribute("aria-pressed", "false");
    textButton.setAttribute("aria-pressed", "true");
  };
  formButton.addEventListener("click", useForm);
  textButton.addEventListener("click", () => {
    useText();
    textarea.focus();
  });
  textarea.addEventListener("input", (event) => {
    if (event.isTrusted) check();
  });
  if (data.kind === "json") {
    toolbar.hidden = true;
    check();
    return;
  }
  if (build()) useForm();
  else useText(); // not valid as it stands: the text, with the error
}

export function mountStructuredInputs(root) {
  const scope = root?.querySelectorAll ? root : document;
  if (scope.matches?.("[data-structured]")) mount(scope);
  scope.querySelectorAll("[data-structured]").forEach(mount);
}

export function initStructuredInput() {
  const start = () => mountStructuredInputs(document);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
  // HTML htmx swapped in (the theme's edit cards, the add dialog): its editors too.
  document.addEventListener("htmx:load", (event) => mountStructuredInputs(event.detail?.elt));
}
