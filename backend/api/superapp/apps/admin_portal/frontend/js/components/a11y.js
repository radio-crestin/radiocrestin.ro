/* Unfold's icons are font ligatures ("arrow_circle_up", "view_column"):
 * screen readers read the word. Hide them from assistive tech, and give a
 * control that is only an icon the name its title says.
 * Runs on load and on every swapped part. */
function quiet(root) {
  root.querySelectorAll?.(".material-symbols-outlined:not([aria-hidden])").forEach((icon) => {
    icon.setAttribute("aria-hidden", "true");
  });
  root.querySelectorAll?.("a[title]:not([aria-label]), button[title]:not([aria-label])").forEach((control) => {
    const words = [...control.childNodes]
      .filter((node) => !(node.nodeType === 1 && node.classList.contains("material-symbols-outlined")))
      .map((node) => node.textContent)
      .join("")
      .trim();
    if (!words) control.setAttribute("aria-label", control.getAttribute("title"));
  });
  // A control that is only one of Unfold's icons and has no title (its icon's
  // word was its only text): the word for that icon (material_icons.py names
  // it on the SVG; <body data-icon-words>, translated).
  let names = {};
  try {
    names = JSON.parse(document.body.dataset.iconWords || "{}");
  } catch {
    names = {};
  }
  root.querySelectorAll?.("a:not([aria-label]):not([title]), button:not([aria-label]):not([title]), label:not([aria-label])").forEach((control) => {
    const icons = control.querySelectorAll("svg[data-icon]");
    if (icons.length !== 1 || control.textContent.trim()) return;
    const word = names[icons[0].dataset.icon];
    if (word) control.setAttribute("aria-label", word);
  });
}

export function initA11y() {
  document.addEventListener("DOMContentLoaded", () => quiet(document));
  document.addEventListener("htmx:load", (event) => quiet(event.detail.elt));
}
