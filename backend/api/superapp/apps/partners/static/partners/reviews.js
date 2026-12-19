/* The partners' review page (partners/admin/partner_reviews.py, its Media): the reply box as a mail composer.
 * ⌘/Ctrl+Enter sends it (htmx posts it in place), the key hint on its button says ⌘ on a Mac; the text grows with
 * what is written (up to 60% of the window, then it scrolls); past 80% of the limit the box counts the characters;
 * a box opened to edit the reply puts the cursor after its text. Also in a box htmx swaps in. */
(function () {
  const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  const COUNT_FROM = 0.8;

  function markModKeys(root) {
    if (!MAC || !root || !root.querySelectorAll) return;
    root.querySelectorAll("[data-partner-mod]").forEach((el) => {
      el.textContent = "⌘ ↵";
    });
  }

  function grow(box) {
    box.style.height = "auto";
    box.style.height = `${box.scrollHeight + 2}px`;
  }

  function count(box) {
    const counter = box.form && box.form.querySelector("[data-partner-count]");
    const max = Number(box.getAttribute("maxlength")) || 0;
    if (!counter || !max) return;
    const length = box.value.length;
    counter.hidden = length < max * COUNT_FROM;
    counter.textContent = `${length} / ${max}`;
    counter.classList.toggle("is-full", length >= max);
  }

  function prepare(root) {
    markModKeys(root);
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll("[data-partner-grow]").forEach((box) => {
      grow(box);
      count(box);
    });
  }

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey)) return;
    const form = event.target.closest && event.target.closest("[data-partner-reply]");
    if (!form) return;
    event.preventDefault();
    form.requestSubmit();
  });
  document.addEventListener("input", (event) => {
    if (!event.target.matches || !event.target.matches("[data-partner-grow]")) return;
    grow(event.target);
    count(event.target);
  });
  document.addEventListener("DOMContentLoaded", () => prepare(document));
  document.addEventListener("htmx:afterSettle", () => {
    prepare(document);
    // "Edit reply": the cursor after the reply's last word, not before its first.
    const box = document.querySelector("[data-partner-reply] textarea[autofocus]");
    if (box && document.activeElement === box) box.setSelectionRange(box.value.length, box.value.length);
  });
})();
