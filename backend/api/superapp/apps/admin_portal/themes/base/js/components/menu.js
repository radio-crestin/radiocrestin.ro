/* elMenu (ui/components/menu.html): a menu behind a button. Opens on click
 * or arrow down, arrows move between items, Esc closes and gives focus back
 * to the button, Tab or a click outside closes it, and so does an item that opens a drawer or a dialog
 * (containers.js: "ui-container-open"). */
export function menu() {
  return {
    open: false,
    init() {
      window.addEventListener("ui-container-open", () => { this.open = false; });
    },
    items() {
      // The list may be teleported to <body> (a menu inside a scrolling table).
      return [...(this.$refs.pop || this.$root).querySelectorAll('[role^="menuitem"]:not([disabled])')];
    },
    toggle() {
      this.open ? this.close() : (this.open = true);
    },
    openAndFocus() {
      this.open = true;
      this.$nextTick(() => this.items()[0]?.focus());
    },
    move(step) {
      const items = this.items();
      if (!items.length) return;
      const at = items.indexOf(document.activeElement);
      items[(at + step + items.length) % items.length].focus();
    },
    close(refocus = false) {
      this.open = false;
      if (refocus) this.$refs.trigger.focus();
    },
  };
}
