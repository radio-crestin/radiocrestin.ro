/* elEditCards (ui/admin/detail_form.html): one card edits at a time. Edit
 * opens a card (and puts the cursor in its first field, without scrolling:
 * the page stays where it was); Cancel puts back what was saved
 * (form.reset()) and closes it; a card that came back with errors starts
 * open. Save is a submit button: Django saves, and with htmx only the page's
 * content comes back, the card where it was (initKeepInPlace). A card with
 * its own Alpine data (a settings section) calls edit() and cancel()
 * from inside it, where this.$root is that card: so the page's root is kept
 * from init(). */
import { FIELD } from "./common.js";

/* A card's Save (a record page's content, or a page's card, swapped with
 * htmx) leaves that card where it was on the screen. htmx puts the
 * new content in before it removes the old, and the browser's scroll
 * anchoring, holding on to a node in the old content, scrolled the page by
 * the new content's height (to its bottom). Other swaps (a live region's
 * refresh, a list) are left to the browser. */
export function initKeepInPlace() {
  let kept = null;
  document.addEventListener("htmx:beforeSwap", (event) => {
    kept = null;
    const { target, shouldSwap } = event.detail;
    if (!shouldSwap || !target || !target.matches(".el-detail, .el-ecard[id]")) return;
    const card = target.matches(".el-ecard") ? target : target.querySelector(".el-ecard.editing[id]");
    if (card) kept = { id: card.id, top: card.getBoundingClientRect().top };
  });
  document.addEventListener("htmx:afterSwap", () => {
    if (!kept) return;
    const { id, top } = kept;
    kept = null;
    const card = document.getElementById(id);
    if (card) window.scrollBy(0, card.getBoundingClientRect().top - top);
  });
}

export function editCards(open) {
  let root = null; // not reactive data: Alpine would wrap the element
  return {
    editing: open || null,
    init() {
      root = this.$root;
    },
    edit(card) {
      if (this.editing && this.editing !== card) this.cancel();
      this.editing = card;
      this.$nextTick(() => {
        const shown = (root ?? this.$root).querySelector(`#ui-card-${card}`);
        // Editors a widget set up while the card was hidden (CodeMirror: EasyMDE, code fields) measured an empty
        // box: they draw themselves again now that they can be seen.
        shown?.querySelectorAll(".CodeMirror").forEach((editor) => editor.CodeMirror?.refresh());
        shown?.querySelector(`.el-erow-input :is(${FIELD})`)?.focus({ preventScroll: true });
      });
    },
    cancel() {
      // Close, then put the saved values back (the same frame: nothing moves).
      this.editing = null;
      (root ?? this.$root).querySelector("form")?.reset();
    },
  };
}
