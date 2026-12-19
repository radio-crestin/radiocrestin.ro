/* Toasts (ui/shell/toasts.html, ui/components/toast.html; DESIGN_SYSTEM.md §13): each leaves after 4 s, 6 s when it
 * carries an action (data-ui-toast-action); the pointer or the keyboard focus on it pauses that, and leaving it
 * gives it half its time again; it fades out in 300 ms, as Stripe's. One marked data-ui-toast-stay (motion.js's
 * "that did not go through") stays until its × closes it. Works for toasts added later too (htmx out-of-band
 * swaps). */
const SHOW_MS = 4000;
const ACTION_MS = 6000;
const LEAVE_MS = 300;

function dismiss(toast) {
  if (toast.dataset.uiLeaving) return;
  toast.dataset.uiLeaving = "1";
  toast.classList.add("out");
  setTimeout(() => toast.remove(), LEAVE_MS);
}

function arm(toast) {
  if (toast.dataset.uiArmed) return;
  toast.dataset.uiArmed = "1";
  if (toast.hasAttribute("data-ui-toast-stay")) return;
  const time = toast.hasAttribute("data-ui-toast-action") ? ACTION_MS : SHOW_MS;
  let timer = setTimeout(() => dismiss(toast), time);
  const pause = () => clearTimeout(timer);
  const resume = () => {
    if (toast.matches(":hover") || toast.contains(document.activeElement)) return;
    clearTimeout(timer);
    timer = setTimeout(() => dismiss(toast), time / 2);
  };
  toast.addEventListener("mouseenter", pause);
  toast.addEventListener("focusin", pause);
  toast.addEventListener("mouseleave", resume);
  toast.addEventListener("focusout", () => setTimeout(resume, 0));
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
