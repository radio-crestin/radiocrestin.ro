/* Live regions (ui/layouts/live.html: hx-trigger="every Ns"): no refresh
 * while the tab is hidden, and after a refresh the values that changed
 * ([data-live-key], compared by key) flash briefly; nothing else moves. */
import { FIELD } from "./common.js";

const before = new Map();

function snapshot(root) {
  const values = new Map();
  root.querySelectorAll("[data-live-key]").forEach((el) => {
    values.set(el.getAttribute("data-live-key"), el.textContent.trim());
  });
  return values;
}

export function initLive() {
  // The region's own refresh says so (X-UI-Live): it is not activity, so it
  // never keeps an idle session alive (ui/utilities/htmx.py). A live region is only
  // triggered by its timer; requests of the controls inside it are not marked.
  document.addEventListener("htmx:configRequest", (event) => {
    const elt = event.detail.elt;
    if (elt && elt.hasAttribute && elt.hasAttribute("data-ui-live")) {
      event.detail.headers["X-UI-Live"] = "1";
    }
  });
  document.addEventListener("htmx:confirm", (event) => {
    if (!event.target.hasAttribute("data-ui-live")) return;
    // Not while the tab is hidden, nor while rows are ticked (a list's bulk
    // selection would be lost).
    if (document.hidden || document.querySelector("input.action-select:checked")) {
      event.preventDefault();
      return;
    }
    // Nor while someone works in a part marked [data-live-hold] (a form
    // being filled in): focus in it, or a field changed from its default.
    const held = [...event.target.querySelectorAll("[data-live-hold]")].some((hold) =>
      hold.contains(document.activeElement) ||
      [...hold.querySelectorAll(FIELD)].some(
        (field) => (field.type === "radio" || field.type === "checkbox")
          ? field.checked !== field.defaultChecked
          : field.tagName === "SELECT"
            ? [...field.options].some((o) => o.selected !== o.defaultSelected)
            : field.value !== field.defaultValue,
      ));
    if (held) event.preventDefault();
  });
  document.addEventListener("htmx:beforeSwap", (event) => {
    const target = event.detail.target;
    if (target && target.hasAttribute("data-ui-live") && target.id) {
      before.set(target.id, snapshot(target));
    }
  });
  document.addEventListener("htmx:afterSettle", (event) => {
    const id = event.detail.target && event.detail.target.id;
    const old = id && before.get(id);
    if (!old) return;
    before.delete(id);
    const fresh = document.getElementById(id);
    if (!fresh) return;
    fresh.querySelectorAll("[data-live-key]").forEach((el) => {
      const key = el.getAttribute("data-live-key");
      if (old.has(key) && old.get(key) !== el.textContent.trim()) {
        el.classList.remove("live-flash");
        void el.offsetWidth; // restart the animation
        el.classList.add("live-flash");
      }
    });
  });
}
