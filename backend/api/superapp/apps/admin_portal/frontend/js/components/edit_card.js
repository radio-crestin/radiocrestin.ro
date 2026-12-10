/* elEditCard (ui/components/edit_card.html): one card of a UIPage that edits
 * in place. Edit opens it (and closes any other open card: one at a time;
 * its first field takes the focus without scrolling the page),
 * Cancel puts back what was saved (form.reset()). Called from Alpine data
 * inside the card (a policy's Settings rows), this.$root is that inner
 * element: so the card's own root is kept from init(). */
import { FIELD, reducedMotion } from "./common.js";

export function editCard(id, open) {
  let root = null; // not reactive data: Alpine would wrap the element
  return {
    editing: Boolean(open),
    init() {
      root = this.$root;
      window.addEventListener("ui-card-open", (event) => {
        if (event.detail !== id && this.editing) this.cancel();
      });
      // A link elsewhere on the page (a setup checklist) opens this card,
      // brings it into view and flashes it once.
      window.addEventListener("ui-card-edit", (event) => {
        if (event.detail !== id) return;
        if (!this.editing) this.edit();
        const card = root ?? this.$root;
        card.scrollIntoView({ block: "nearest", behavior: reducedMotion() ? "auto" : "smooth" });
        card.classList.remove("el-flash");
        void card.offsetWidth;  // restart the animation
        card.classList.add("el-flash");
        setTimeout(() => card.classList.remove("el-flash"), 1300);
      });
    },
    edit() {
      window.dispatchEvent(new CustomEvent("ui-card-open", { detail: id }));
      this.editing = true;
      this.$nextTick(() => {
        (root ?? this.$root).querySelector(`.el-erow-input :is(${FIELD})`)?.focus({ preventScroll: true });
      });
    },
    cancel() {
      (root ?? this.$root).querySelector("form")?.reset();
      this.editing = false;
    },
  };
}
