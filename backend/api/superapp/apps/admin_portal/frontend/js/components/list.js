/* List pages (ui/admin/change_list.html).
 * - elBulk (on the list's form, $root): the floating bulk bar counts ticked rows (also after htmx swapped
 *   the table), ticks all with the header box, tints ticked rows, Esc clears.
 * - Sorting links in the table header ask htmx for the results only.
 * - Rows open their record on a click anywhere in the row (every change
 *   list, .el-table tables, record pages too): the link in the first cell or
 *   one marked data-row-link; Ctrl/⌘/middle click opens a new tab; clicks
 *   on boxes, buttons and links stay theirs; keyboard: the row's link (Tab,
 *   Enter), the row shows the focus.
 * - elLook: the quick look keeps ?look=<pk> in the URL while it is open (on
 *   its own list; over another page that page's URL stays).
 * - "N" runs the page's primary action ([data-ui-primary]); "/" focuses the
 *   page's search ([data-list-search]), else opens the search palette. */
const ROW_BOX = "input.action-select";

export function bulk() {
  return {
    count: 0,
    get label() {
      return (document.documentElement.lang || "en").startsWith("de")
        ? `${this.count} ausgewählt`
        : `${this.count} selected`;
    },
    init() {
      this.$root.addEventListener("change", (event) => {
        const box = event.target;
        if (box.id === "action-toggle") {
          this.$root.querySelectorAll(ROW_BOX).forEach((row) => {
            row.checked = box.checked;
          });
        }
        if (box.matches("#action-toggle, " + ROW_BOX)) this.update();
      });
      this.update();
    },
    update() {
      const boxes = [...this.$root.querySelectorAll(ROW_BOX)];
      this.count = boxes.filter((box) => box.checked).length;
      boxes.forEach((box) => box.closest("tr")?.classList.toggle("sel", box.checked));
      const toggle = this.$root.querySelector("#action-toggle");
      if (toggle) {
        toggle.checked = boxes.length > 0 && this.count === boxes.length;
        toggle.indeterminate = this.count > 0 && this.count < boxes.length;
      }
    },
    clear() {
      if (!this.count) return;
      this.$root.querySelectorAll(ROW_BOX + ", #action-toggle").forEach((box) => {
        box.checked = false;
      });
      this.update();
    },
  };
}

export function look() {
  return {
    init() {
      const url = new URL(window.location.href);
      // Opened over another page (a record named there, ui.admin.look_attrs):
      // that page's address stays as it is.
      const list = this.$el.getAttribute("data-look-list");
      if (list && url.pathname !== list) return;
      const id = this.$el.getAttribute("data-look-pk");
      if (id && url.searchParams.get("look") !== id) {
        url.searchParams.set("look", id);
        history.replaceState(history.state, "", url);
      }
      this.$watch("openModal", (open) => {
        if (open) return;
        const now = new URL(window.location.href);
        if (now.searchParams.has("look")) {
          now.searchParams.delete("look");
          history.replaceState(history.state, "", now);
        }
      });
    },
  };
}

function enhanceSorting(root) {
  root.querySelectorAll("[data-ui-list] #result_list thead a[href]").forEach((link) => {
    if (link.hasAttribute("hx-get")) return;
    link.setAttribute("hx-get", link.getAttribute("href"));
    link.setAttribute("hx-target", "#ui-results");
    link.setAttribute("hx-swap", "outerHTML");
    link.setAttribute("hx-push-url", "true");
    if (window.htmx) window.htmx.process(link);
  });
}

// Tables whose rows open their record: every change list (ours and
// Unfold's), our tables (.el-table, record pages too) and any table marked
// data-ui-rows. Opt out with data-no-row-link on the table or around it.
const ROW_TABLES = "#result_list, table.el-table, table[data-ui-rows]";
const OWN_CLICK = "a, button, input, label, select, textarea, summary, [role=button], [x-on\\:click], [hx-get], [hx-post]";

// The row's record: a link marked data-row-link, else the link in the
// row's first cell (after the tick box), else the first link in the row to
// a record's page (…/change/: a list whose first column is a status pill,
// e.g. Alerts). No such link: the row is plain.
function rowLink(row) {
  const marked = row.querySelector("a[data-row-link][href]");
  if (marked) return marked;
  const cell = [...row.cells].find((c) => !c.classList.contains("action-checkbox") && !c.querySelector("input.action-select"));
  const first = cell?.querySelector("a[href]:not([href^='#']):not([target]):not([download])");
  return first || row.querySelector("td a[href$='/change/']:not([target])") || null;
}

function rowTable(row) {
  const table = row?.closest(ROW_TABLES);
  return table && !table.closest("[data-no-row-link]") ? table : null;
}

function markRows(root) {
  root.querySelectorAll(":is(#result_list, table.el-table, table[data-ui-rows]) tbody tr").forEach((row) => {
    row.classList.toggle("el-row-link", Boolean(rowTable(row) && rowLink(row)));
  });
}

// A tick box's whole cell is its target (at least 24 px, WCAG 2.5.8; UX
// ): a click beside the box ticks it instead of opening the row.
function tickCell(event) {
  const cell = event.target.closest("td, th");
  if (!cell || event.target.closest(OWN_CLICK) || !cell.closest(ROW_TABLES)) return false;
  const boxes = cell.querySelectorAll("input[type=checkbox]");
  if (boxes.length !== 1 || boxes[0].disabled) return false;
  boxes[0].click();
  return true;
}

function openRow(event) {
  if (tickCell(event)) return;
  const row = event.target.closest("tbody tr.el-row-link");
  if (!row || !rowTable(row) || event.target.closest(OWN_CLICK)) return;
  if (String(window.getSelection?.() || "").trim()) return; // selecting text, not opening
  const link = rowLink(row);
  if (!link) return;
  if (event.metaKey || event.ctrlKey || event.button === 1) {
    window.open(link.href, "_blank", "noopener");
  } else {
    link.click();
  }
}

export function initList() {
  document.addEventListener("DOMContentLoaded", () => {
    enhanceSorting(document);
    markRows(document);
  });
  document.addEventListener("htmx:afterSettle", () => {
    enhanceSorting(document);
    markRows(document);
  });
  document.addEventListener("click", openRow);
  document.addEventListener("auxclick", (event) => {
    if (event.button === 1) openRow(event);
  });
  document.addEventListener("keydown", (event) => {
    const field = event.target.closest("input, textarea, select, [contenteditable]");
    if (field || event.metaKey || event.ctrlKey || event.altKey) return;
    if (event.key === "/") {
      // "/" searches: the page's own search when it has one, else the palette.
      if (document.querySelector("[aria-modal='true']:not([hidden])")?.offsetParent) return;
      event.preventDefault();
      const search = document.querySelector("[data-list-search]");
      if (search?.offsetParent) search.focus();
      else window.dispatchEvent(new CustomEvent("opencommand"));
      return;
    }
    if (event.key.toLowerCase() !== "n") return;
    const primary = document.querySelector("[data-ui-primary]");
    if (primary) {
      event.preventDefault();
      primary.click();
    }
  });
}

// A record named on another page (ui.admin.look_attrs): a plain click opens
// its quick look ("ui-look", htmx); Ctrl/⌘, Shift, Alt or the middle button
// open its page as a normal link.
document.addEventListener("click", (event) => {
  const link = event.target instanceof Element ? event.target.closest("a[data-look-link]") : null;
  if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  if (window.htmx) window.htmx.trigger(link, "ui-look");
});

