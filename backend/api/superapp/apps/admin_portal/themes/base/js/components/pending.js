/* The pending toast (DESIGN_SYSTEM.md §9 "Toast"): a form or button marked data-ui-pending="Duplicating…" shows that
 * toast (a spinner, it stays) while its POST loads the next page. The status wizards themselves are container frames
 * (ui/wizard.py; js/components/containers.js posts, swaps and closes them). */

function pendingToast(text) {
  const region = document.getElementById("ui-toasts");
  if (!region || !text) return;
  const toast = document.createElement("div");
  toast.className = "el-toast el-toast-pending";
  toast.setAttribute("role", "status");
  toast.setAttribute("data-ui-toast", "");
  toast.setAttribute("data-ui-toast-stay", "");
  const spinner = document.createElement("span");
  spinner.className = "el-spinner";
  spinner.setAttribute("aria-hidden", "true");
  const words = document.createElement("span");
  words.textContent = text;
  toast.append(spinner, words);
  region.append(toast);
}

export function initPendingToasts() {
  document.addEventListener("submit", (event) => {
    const form = event.target;
    const marked = event.submitter?.closest("[data-ui-pending]") || form.closest?.("[data-ui-pending]");
    if (marked && !event.defaultPrevented) pendingToast(marked.dataset.uiPending);
  });
}
