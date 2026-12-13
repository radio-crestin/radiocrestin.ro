/* elRecordPicker (ui/components/record_picker.html, ui/utilities/pickers.py):
 * "select all shown", the ticked count (sent as `ui-picked`, detail {count},
 * so the form around can say "Add 3 items"), and the quick look: a
 * click on a name shows the record in a small card; Ctrl/⌘, Shift or the
 * middle button keep the link's own behaviour (its page, a new tab). */
export function recordPicker() {
  return {
    peekRow: null,
    init() {
      this.$root.addEventListener("change", (event) => {
        if (event.target.name === this.$root.dataset.name) this.announce();
      });
      this.$root.addEventListener("htmx:afterSettle", () => this.announce());
      this.$nextTick(() => this.announce());
    },
    boxes() {
      return [...this.$root.querySelectorAll(`tbody input[type=checkbox][name="${this.$root.dataset.name}"]`)];
    },
    count() {
      const name = this.$root.dataset.name;
      return this.$root.querySelectorAll(`input[name="${name}"]:checked, input[type=hidden][name="${name}"]`).length;
    },
    announce() {
      const all = this.$root.querySelector("thead input[type=checkbox]");
      const boxes = this.boxes();
      if (all) all.checked = boxes.length > 0 && boxes.every((box) => box.checked);
      this.$root.dispatchEvent(new CustomEvent("ui-picked", { bubbles: true, detail: { count: this.count() } }));
    },
    all(on) {
      this.boxes().forEach((box) => {
        box.checked = on;
      });
      this.announce();
    },
    peek(event, link) {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
      event.preventDefault();
      this.peekRow = JSON.parse(link.dataset.peek);
      this.$nextTick(() => {
        const card = this.$refs.peek;
        // The row's own cells (tags; no HTML strings: the CSP build has no x-html).
        const tags = [...(link.closest("tr")?.querySelectorAll("[data-peek-tag]") || [])];
        card.querySelector("[data-peek-tags]")?.replaceChildren(
          ...tags.map((cell) => {
            const span = document.createElement("span");
            span.append(...[...cell.childNodes].map((node) => node.cloneNode(true)));
            return span;
          }),
        );
        const box = link.getBoundingClientRect();
        card.style.left = `${Math.max(16, Math.min(box.left, window.innerWidth - card.offsetWidth - 16))}px`;
        card.style.top = `${box.bottom + 4}px`;
        card.focus({ preventScroll: true });
        this.peekLink = link;
      });
    },
    closePeek() {
      this.peekRow = null;
      this.peekLink?.focus({ preventScroll: true });
    },
  };
}
