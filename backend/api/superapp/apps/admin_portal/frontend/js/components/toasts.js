/* Toasts (ui/shell/toasts.html): each fades out after a few seconds (longer
 * while the pointer is on it), × closes it at once. One with a next step
 * (data-ui-toast-stay, e.g. "Approve and apply") stays until it is closed. Works for toasts added
 * later too (htmx out-of-band swaps). */
const SHOW_MS = 6000;

function dismiss(toast) {
  if (toast.dataset.uiLeaving) return;
  toast.dataset.uiLeaving = "1";
  toast.classList.add("out");
  setTimeout(() => toast.remove(), 160);
}

function arm(toast) {
  if (toast.dataset.uiArmed) return;
  toast.dataset.uiArmed = "1";
  if (toast.hasAttribute("data-ui-toast-stay")) return;
  let timer = setTimeout(() => dismiss(toast), SHOW_MS);
  toast.addEventListener("mouseenter", () => clearTimeout(timer));
  toast.addEventListener("mouseleave", () => {
    timer = setTimeout(() => dismiss(toast), SHOW_MS / 2);
  });
}

export function initToasts() {
  const armAll = () => document.querySelectorAll("[data-ui-toast]").forEach(arm);
  document.addEventListener("click", (event) => {
    const close = event.target.closest("[data-ui-toast-close]");
    if (close) dismiss(close.closest("[data-ui-toast]"));
  });
  document.addEventListener("DOMContentLoaded", armAll);
  document.addEventListener("htmx:afterSettle", armAll);
  document.addEventListener("htmx:oobAfterSwap", armAll);
}
