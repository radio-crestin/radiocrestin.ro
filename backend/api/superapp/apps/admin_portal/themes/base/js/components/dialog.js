import { reducedMotion } from "./common.js";

/* A dialog loaded into #modal-content takes the focus (WCAG 2.4.3): the first field with an error, else [data-autofocus],
 * else its first field (a searchable selector's button too), else its
 * primary button. Focus already inside the new content stays where it is,
 * also when it got there before the next frame (someone quick, or a test:
 * the field they are typing in keeps the focus). */
const FIELDS = "input:not([type=hidden]):not([disabled]):not(.el-combo-src):not(.el-sr), textarea:not([disabled]), button.el-cb";

function first(box) {
  const visible = (el) => el && el.checkVisibility();
  const error = [...box.querySelectorAll(`.el-field-bad :is(${FIELDS}), [aria-invalid="true"]`)].find(visible);
  if (error) return error;
  const marked = box.querySelector("[data-autofocus]");
  if (visible(marked)) return marked;
  const field = [...box.querySelectorAll(FIELDS)].find(visible);
  return field || box.querySelector(".el-dialog-foot .el-btn-primary") || box.querySelector(".el-dialog-foot button");
}

// A submit the dialog refuses shakes it once (DESIGN_SYSTEM.md §6): the browser's own check (a required field left
// empty) or the server's answer with errors; not when the person asked for less motion.
const ERRORS = '[aria-invalid="true"], .errorlist, .el-err, .el-field-bad';

function shake(box) {
  if (reducedMotion() || box.classList.contains("el-shake")) return;
  box.classList.remove("el-shaken");
  box.classList.add("el-shake");
  // el-shaken (no animation) rather than none: dropping the class would replay the dialog's entrance.
  const done = (event) => {
    if (event.target !== box) return; // a child's animation
    box.classList.replace("el-shake", "el-shaken");
    box.removeEventListener("animationend", done);
  };
  box.addEventListener("animationend", done);
}

export function initDialogFocus() {
  document.addEventListener("invalid", (event) => {
    const box = document.getElementById("modal-content");
    if (box && box.contains(event.target)) shake(box);
  }, true);
  document.addEventListener("htmx:afterSettle", (event) => {
    // event.target: what was swapped in (an outerHTML swap leaves detail.target detached).
    const box = document.getElementById("modal-content");
    if (box && event.detail.target === box) box.classList.remove("el-shaken"); // a new dialog: its entrance again
    const sent = (event.detail.requestConfig?.verb || "").toLowerCase() === "post";
    if (box && sent && box.contains(event.target) && box.querySelector(ERRORS)) shake(box);
  });
  // A dialog that took the person to another page (an add dialog's new record,
  // loaded into #main-content) closes: the page is what they see now.
  document.addEventListener("htmx:afterSwap", (event) => {
    if (event.detail.target?.id !== "main-content") return;
    const root = window.Alpine?.$data?.(document.documentElement);
    if (root && "openModal" in root && root.openModal) root.openModal = false;
  });
  document.addEventListener("htmx:afterSettle", (event) => {
    const box = document.getElementById("modal-content");
    const target = event.detail.target;
    if (!box || !target || !(target === box || box.contains(target))) return;
    const settled = () => box.contains(document.activeElement) && document.activeElement !== box;
    if (settled()) return;
    requestAnimationFrame(() => {
      if (!settled()) first(box)?.focus({ preventScroll: false });
    });
  });
}
