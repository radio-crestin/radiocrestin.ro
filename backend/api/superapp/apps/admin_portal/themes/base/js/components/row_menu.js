/* elRowMenu (ui/list/row_menu_host.html): the list's one "…" menu. A row has only its button (results.html,
 * data-row-menu: the URL of its menu); opening it asks the server for that row's actions (ui/record_views.py
 * row_menu: what this person may do with this record), shows them in this one menu and places it under the button.
 * The keyboard as every menu (elMenu): a click, Enter or Space toggles it, ↓ opens it on its first item, the arrows
 * move, Esc closes it and gives focus back to the button, Tab or a click outside closes it, and so does an item that
 * opens a drawer or a dialog ("ui-container-open"). */
const state = new WeakMap(); // host → { button, listeners } (DOM nodes kept out of Alpine's reactive state)

function placeholder(text, busy) {
  const line = document.createElement("div");
  line.className = "el-row-menu-note";
  line.setAttribute("role", "none");
  if (busy) line.setAttribute("aria-busy", "true");
  line.textContent = text;
  return line;
}

export function rowMenu() {
  return {
    open: false,
    init() {
      const own = { button: null };
      state.set(this.$root, own);
      const onClick = (event) => {
        const button = event.target.closest?.("[data-row-menu]");
        if (button) {
          event.preventDefault();
          if (this.open && own.button === button) this.close();
          else this.openFor(button, false);
        } else if (this.open && !this.$refs.pop.contains(event.target)) {
          this.close();
        }
      };
      const onKey = (event) => {
        const button = event.target.closest?.("[data-row-menu]");
        if (button && event.key === "ArrowDown") {
          event.preventDefault();
          this.openFor(button, true);
        }
      };
      const onMove = () => { if (this.open) this.place(); };
      const onContainer = () => this.close();
      own.listeners = [
        [document, "click", onClick], [document, "keydown", onKey], [window, "scroll", onMove, true],
        [window, "resize", onMove], [window, "ui-container-open", onContainer],
      ];
      for (const [target, type, handler, capture] of own.listeners) target.addEventListener(type, handler, capture);
    },
    destroy() {
      const own = state.get(this.$root);
      for (const [target, type, handler, capture] of own?.listeners || []) target.removeEventListener(type, handler, capture);
      state.delete(this.$root);
    },
    async openFor(button, focusFirst) {
      const own = state.get(this.$root);
      if (own.button && own.button !== button) own.button.setAttribute("aria-expanded", "false");
      own.button = button;
      button.setAttribute("aria-expanded", "true");
      this.$refs.pop.setAttribute("aria-label", button.getAttribute("aria-label") || "");
      this.$refs.list.replaceChildren(placeholder("…", true));
      this.open = true;
      await this.$nextTick();
      this.place();
      let nodes;
      try {
        const response = await fetch(button.dataset.rowMenu, { credentials: "same-origin" });
        if (!response.ok) throw new Error(String(response.status));
        const page = new DOMParser().parseFromString(await response.text(), "text/html");
        nodes = [...(page.querySelector(".el-pop-list")?.childNodes || [])];
      } catch {
        nodes = [placeholder(this.$root.dataset.failed || "", false)];
      }
      if (own.button !== button || !this.open) return; // another row's menu opened meanwhile
      this.$refs.list.replaceChildren(...nodes);
      window.htmx?.process(this.$refs.list);
      await this.$nextTick();
      this.place();
      if (focusFirst) this.items()[0]?.focus();
    },
    items() {
      return [...this.$refs.list.querySelectorAll('[role^="menuitem"]:not([disabled])')];
    },
    move(step) {
      const items = this.items();
      if (!items.length) return;
      const at = items.indexOf(document.activeElement);
      items[(at + step + items.length) % items.length].focus();
    },
    place() {
      const button = state.get(this.$root)?.button;
      if (!button?.isConnected) {
        this.close();
        return;
      }
      const pop = this.$refs.pop;
      const box = button.getBoundingClientRect();
      const width = pop.offsetWidth;
      const height = pop.offsetHeight;
      let top = box.bottom + 4;
      if (top + height > window.innerHeight - 8 && box.top - 4 - height >= 8) top = box.top - 4 - height;
      pop.style.left = `${Math.max(8, Math.min(box.right - width, window.innerWidth - width - 8))}px`;
      pop.style.top = `${top}px`;
    },
    close(refocus = false) {
      if (!this.open) return;
      this.open = false;
      const button = state.get(this.$root)?.button;
      button?.setAttribute("aria-expanded", "false");
      if (refocus) button?.focus();
    },
  };
}
