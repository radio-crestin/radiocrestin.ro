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

export function initDialogFocus() {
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
