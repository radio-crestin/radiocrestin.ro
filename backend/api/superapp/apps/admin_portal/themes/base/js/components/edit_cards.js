/* A UIPage's edit cards (ui/components/edit_card.html, elEditCard) keep their place on a Save. A record page has no
 * edit-in-place any more: its changes happen in a drawer or a dialog (containers.js). */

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
