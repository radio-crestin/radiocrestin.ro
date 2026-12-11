/* The partners' review page (partners/admin/partner_reviews.py, its Media): ⌘/Ctrl+Enter in the reply box sends it
 * (htmx posts it in place), the key hint on its button says ⌘ on a Mac (also in a box htmx swaps in), and a box
 * opened to edit the reply puts the cursor after its text. */
(function () {
  const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

  function markModKeys(root) {
    if (!MAC || !root || !root.querySelectorAll) return;
    root.querySelectorAll("[data-partner-mod]").forEach((el) => {
      el.textContent = "⌘ ↵";
    });
  }

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey)) return;
    const form = event.target.closest && event.target.closest("[data-partner-reply]");
    if (!form) return;
    event.preventDefault();
    form.requestSubmit();
  });
  document.addEventListener("DOMContentLoaded", () => markModKeys(document));
  document.addEventListener("htmx:afterSwap", (event) => markModKeys(event.detail && event.detail.target));
  document.addEventListener("htmx:afterSettle", () => {
    markModKeys(document);
    // "Edit reply": the cursor after the reply's last word, not before its first.
    const box = document.querySelector("[data-partner-reply] textarea[autofocus]");
    if (box && document.activeElement === box) box.setSelectionRange(box.value.length, box.value.length);
  });
})();
