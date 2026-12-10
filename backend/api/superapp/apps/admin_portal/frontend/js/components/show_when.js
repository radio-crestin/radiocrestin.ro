/* A form row that applies only for one value of another field (a form
 * field's `ui_show_when = (field, value)`, ui_show_when filter): e.g. a
 * user's Sites only for the Site administrator role. The server draws the
 * start; this follows every change, a Cancel (form reset) and swapped-in
 * forms. Without JavaScript the server's state stays. */
function sync(form) {
  for (const row of form.querySelectorAll("[data-show-when]")) {
    const control = form.elements.namedItem(row.dataset.showWhen);
    if (!control) continue;
    row.hidden = control.value !== row.dataset.showIs;
  }
}

export function initShowWhen() {
  const onChange = (event) => {
    const form = event.target.closest?.("form") || event.target.form;
    if (form?.querySelector("[data-show-when]")) sync(form);
  };
  document.addEventListener("change", onChange);
  // reset fires before the values are put back.
  document.addEventListener("reset", (event) => {
    const form = event.target;
    if (form?.querySelector?.("[data-show-when]")) setTimeout(() => sync(form));
  });
}
