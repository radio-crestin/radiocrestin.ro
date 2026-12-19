/* "Copy" buttons (data-copy="text", data-copied="Copied"): copy the text and
 * say so for two seconds. A button with words swaps its words (with an icon:
 * the words in [data-copy-words]); an icon button gets the class "copied" (a
 * tick) and the word in its label. */
export function initCopy() {
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-copy]");
    if (!button || !navigator.clipboard) return;
    navigator.clipboard.writeText(button.getAttribute("data-copy")).then(() => {
      const copied = button.getAttribute("data-copied") || "";
      const words = button.querySelector("[data-copy-words]");
      if (words) {
        // An icon and words: the words say it.
        const label = words.textContent;
        if (copied) words.textContent = copied;
        setTimeout(() => {
          words.textContent = label;
        }, 2000);
      } else if (button.querySelector("svg")) {
        const label = button.getAttribute("aria-label");
        button.classList.add("copied");
        if (copied) button.setAttribute("aria-label", copied);
        setTimeout(() => {
          button.classList.remove("copied");
          if (label) button.setAttribute("aria-label", label);
        }, 2000);
      } else {
        const label = button.textContent;
        if (copied) button.textContent = copied;
        setTimeout(() => {
          button.textContent = label;
        }, 2000);
      }
    });
  });
}
