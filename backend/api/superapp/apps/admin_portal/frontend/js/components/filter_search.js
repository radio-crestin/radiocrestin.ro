/* A long filter list can be searched: a section of the
 * Filters panel with more than six choices gets a search field above them;
 * typing hides the choices whose words don't contain it (ticked ones stay,
 * so nothing chosen disappears). The words come from the page (the panel's
 * data-search-label, "Search %s"), so they are in the reader's language. */
const MIN_CHOICES = 7;

function prepare(section) {
  if (section.dataset.searchReady) return;
  const boxes = section.querySelectorAll('input[type="checkbox"]');
  if (boxes.length < MIN_CHOICES) return;
  section.dataset.searchReady = "1";
  const heading = section.querySelector("label.block, legend");
  const title = (heading?.textContent || "").trim().replace(/^(By|Nach)\s+/i, "");
  const template = section.closest("[data-search-label]")?.dataset.searchLabel || "Search %s";
  const input = document.createElement("input");
  input.type = "search";
  input.className = "el-input el-fp-q";
  input.autocomplete = "off";
  input.placeholder = template.replace("%s", title);
  input.setAttribute("aria-label", input.placeholder);
  const options = [...boxes].map((box) => box.closest("label")?.parentElement || box);
  input.addEventListener("input", () => {
    const wanted = input.value.trim().toLowerCase();
    for (const option of options) {
      const box = option.querySelector('input[type="checkbox"]');
      const words = option.textContent.trim().toLowerCase();
      option.hidden = Boolean(wanted) && !words.includes(wanted) && !box?.checked;
    }
  });
  const list = boxes[0].closest("label")?.parentElement?.parentElement;
  (list || section).before(input);
}

export function initFilterSearch() {
  const run = () => document.querySelectorAll(".el-fp-sec").forEach(prepare);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run);
  else run();
  document.addEventListener("htmx:afterSettle", run);
}
