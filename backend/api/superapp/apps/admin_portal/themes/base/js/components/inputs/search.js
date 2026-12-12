/* elSearchInput (themes/base/templates/components/inputs/search.html): its key ("/") focuses the field from anywhere on the
 * page, unless someone is typing elsewhere; the × clears it and keeps the focus. CSS shows and hides the × and the
 * key hint from the field's state. */
const TYPING = "input, textarea, select, [contenteditable=''], [contenteditable='true']";

export function searchInput() {
  return {
    field() {
      return this.$root.querySelector("input");
    },
    shortcut(event) {
      const key = this.$root.dataset.shortcut;
      // "/" is the page's: list.js focuses the field marked data-list-search (this one).
      if (!key || key === "/" || event.defaultPrevented || event.key !== key || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.target.closest?.(TYPING) || !this.$root.checkVisibility()) return;
      event.preventDefault();
      this.field().focus();
    },
    clear() {
      const field = this.field();
      field.value = "";
      field.dispatchEvent(new Event("input", { bubbles: true }));
      field.dispatchEvent(new Event("change", { bubbles: true }));
      field.focus();
    },
  };
}
