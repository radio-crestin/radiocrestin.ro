/* Settings pages (settings_groups/templates/admin_portal/settings_groups/; DESIGN_SYSTEM.md §15).
 *
 * elSettingsSearch: the index's search filters its cards while typing (each card's data-search holds its words, in
 * lower case); a heading whose cards are all hidden hides too, and "No settings match your search." shows when none
 * is left. Without scripts the search is a GET the server filters by.
 *
 * elInstantForm: a form whose every choice applies at once (Appearance, Notifications). Each row posts its one value
 * with htmx (hx-post, hx-trigger="change", hx-params="<its name>", hx-swap="none"); the answer is its toast, out of
 * band ("Couldn't save" comes with status 400, swapped in all the same). The page takes a mode, density, motion or
 * page width as soon as it is picked (on <html>, as the account menu and ui/preferences.py do); a refused choice, or
 * one that got no answer, goes back to the saved one.
 *
 * elSettingsForm: the older name of elDirtyForm (dirty_form.js). */
import { dirtyForm } from "./dirty_form.js";

export function settingsSearch() {
  return {
    filter(value) {
      const words = value.toLocaleLowerCase().split(/\s+/).filter(Boolean);
      let shown = 0;
      this.$root.querySelectorAll("[data-settings-section]").forEach((section) => {
        let left = 0;
        section.querySelectorAll("[data-search]").forEach((card) => {
          const match = words.every((word) => card.dataset.search.includes(word));
          card.hidden = !match;
          if (match) left += 1;
        });
        section.hidden = left === 0;
        shown += left;
      });
      const none = this.$root.querySelector("[data-settings-none]");
      if (none) none.hidden = shown > 0;
    },
  };
}

export const settingsForm = dirtyForm;

function inputs(root, name) {
  return [...root.querySelectorAll("input, select")].filter((field) => field.name === name && field.type !== "hidden");
}

function read(root, name) {
  const [first, ...more] = inputs(root, name);
  if (!first) return null;
  if (first.type === "radio") return [first, ...more].find((radio) => radio.checked)?.value ?? null;
  if (first.type === "checkbox") return first.checked;
  return first.value;
}

function write(root, name, value) {
  for (const field of inputs(root, name)) {
    if (field.type === "radio") field.checked = field.value === value;
    else if (field.type === "checkbox") field.checked = value;
    else {
      field.value = value;
      field.dispatchEvent(new Event("change")); // the searchable select shows it (not bubbling: no new request)
    }
  }
}

/* The page as the person sees it, at once: mode, density, motion and page width live on <html>. */
function show(name, value) {
  const html = document.documentElement;
  if (name === "theme") window.Alpine?.$data(html)?.switchTheme?.(value === "system" ? "auto" : value);
  else if (name === "density") html.dataset.density = value;
  else if (name === "motion") html.dataset.motion = value;
  else if (name === "page_width") html.dataset.pageWidth = value;
}

export function instantForm() {
  return {
    init() {
      const root = this.$root;
      const saved = {};
      root.querySelectorAll("[hx-params]").forEach((row) => {
        const name = row.getAttribute("hx-params");
        saved[name] = read(root, name);
      });
      root.addEventListener("change", (event) => {
        if (event.target.name in saved) show(event.target.name, read(root, event.target.name));
      });
      root.addEventListener("htmx:beforeSwap", (event) => {
        if (event.detail.xhr?.status !== 400) return;
        event.detail.shouldSwap = true; // "Couldn't save", out of band
        event.detail.isError = false; // said by that toast (motion.js would add its own)
      });
      root.addEventListener("htmx:afterRequest", (event) => {
        const name = event.detail.elt?.getAttribute?.("hx-params");
        if (!name || !(name in saved)) return;
        if (event.detail.successful && event.detail.xhr?.status < 400) { // a 400 is let through as a success (above)
          saved[name] = read(root, name);
          return;
        }
        write(root, name, saved[name]);
        show(name, saved[name]);
      });
    },
  };
}
