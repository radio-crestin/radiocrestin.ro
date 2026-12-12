/* The diff view (ui/components/diff.html, ui/diffs.py): folds unchanged lines
 * ("Show N hidden lines"), collapses large files, switches unified / side by
 * side (remembered in this browser) and opens a collapsed file its link in the
 * list jumps to. Without this script everything is shown. One listener on the
 * document: views htmx swaps in work as well, each set up once. */
const KEY = "ui.diffView";

function remembered() {
  try {
    return localStorage.getItem(KEY) === "split" ? "split" : "unified";
  } catch {
    return "unified";
  }
}

function show(root, mode) {
  root.querySelectorAll("[data-diff-view]").forEach((table) => {
    const view = table.dataset.diffView;
    table.hidden = view !== "always" && view !== mode;
  });
  root.querySelectorAll("[data-diff-mode]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.diffMode === mode));
  });
}

function setUp(root) {
  if (root.dataset.diffReady) return;
  root.dataset.diffReady = "1";
  root.querySelectorAll("[data-fold]").forEach((row) => (row.hidden = true));
  root.querySelectorAll("[data-fold-button]").forEach((row) => (row.hidden = false));
  root.querySelectorAll("details[data-collapse]").forEach((file) => (file.open = false));
  const modes = root.querySelector("[data-diff-modes]");
  if (modes) modes.hidden = false;
  show(root, remembered());
}

function setUpAll(scope) {
  const root = scope?.querySelectorAll ? scope : document;
  if (root.matches?.("[data-diff]")) setUp(root);
  root.querySelectorAll("[data-diff]").forEach(setUp);
}

function onClick(event) {
  const root = event.target.closest?.("[data-diff]");
  if (!root) return;
  const fold = event.target.closest("[data-show-fold]");
  if (fold) {
    const id = fold.dataset.showFold;
    root.querySelectorAll("[data-fold]").forEach((row) => {
      if (row.dataset.fold === id) row.hidden = false;
    });
    root.querySelectorAll("[data-fold-button]").forEach((row) => {
      if (row.dataset.foldButton === id) row.hidden = true;
    });
    return;
  }
  const mode = event.target.closest("[data-diff-mode]");
  if (mode) {
    const chosen = mode.dataset.diffMode;
    try {
      localStorage.setItem(KEY, chosen);
    } catch {
      /* a private window: this page only */
    }
    document.querySelectorAll("[data-diff]").forEach((each) => show(each, chosen));
    return;
  }
  const jump = event.target.closest("[data-diff-jump]");
  if (jump) {
    const target = document.getElementById(jump.getAttribute("href").slice(1));
    if (target?.tagName === "DETAILS") target.open = true;
  }
}

export function initDiff() {
  const start = () => setUpAll(document);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
  document.addEventListener("htmx:load", (event) => setUpAll(event.detail?.elt));
  document.addEventListener("click", onClick);
}
