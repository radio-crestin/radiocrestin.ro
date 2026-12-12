/* The theme's list page and data table (ui/admin/change_list.html, results.html; DESIGN_SYSTEM.md §10).
 * - elDataList (the list page, $root): counts the ticked rows (the floating bulk bar shows while any is ticked;
 *   "Select all 844" ticks the other pages too: Django's select_across), the header box ticks the page, Esc or ✕
 *   unticks; while htmx fetches the results (a view, a filter, sorting, a page) the rows turn into skeleton bars
 *   after 150 ms (a search keeps the old rows, its icon turns into a spinner; a page turn shows them at the page's
 *   top, as a page load would: motion.js); a failed fetch shows the banner with "Try again".
 * - elListSearch: the search field's ✕ (shown while it has text) clears it and searches again.
 * - The search's words are marked in the rows (<mark>, on text nodes only: no HTML is parsed).
 * - elNotice: a notice × hides; a cookie keeps it hidden on the next visits (the server leaves it out).
 * - Tables that scroll sideways ([data-dt-scroll]) show a soft shadow on the side that has more
 *   (--dt-more-start / --dt-more-end); a table that fits gets `is-fit` (no scroll box, so its header can stick
 *   under the top bar). */
import { toTop, turnsPage } from "./motion.js";

const ROW_BOX = "input.action-select";
const SKELETON_AFTER_MS = 150;
const RESULTS = "ui-results";

function isResults(event) {
  return event.detail?.target?.id === RESULTS;
}

function fromSearch(event) {
  return event.detail?.elt?.id === "changelist-search";
}

export function dataList() {
  let root = null; // not reactive data: Alpine would wrap the element
  let timer = 0;
  return {
    count: 0,
    allOnPage: false,
    across: false,
    failed: false,
    retryUrl: "",
    get label() {
      if (this.across) return root?.dataset.allSelected || "";
      return `${this.count} ${root?.dataset.selected || ""}`;
    },
    init() {
      root = this.$root;
      root.addEventListener("change", (event) => {
        const box = event.target;
        if (box.id === "action-toggle") {
          root.querySelectorAll(ROW_BOX).forEach((row) => {
            row.checked = box.checked;
          });
        }
        if (box.matches("#action-toggle, " + ROW_BOX)) this.update();
      });
      root.addEventListener("htmx:beforeRequest", (event) => {
        if (!isResults(event)) return;
        this.failed = false;
        clearTimeout(timer);
        const target = event.detail.target;
        if (fromSearch(event)) {
          // Stripe: the old rows stay while the new ones come.
          event.detail.elt.classList.add("busy");
          return;
        }
        timer = setTimeout(() => {
          target.classList.add("is-loading");
          target.setAttribute("aria-busy", "true");
          if (turnsPage(event.detail)) toTop();
        }, SKELETON_AFTER_MS);
      });
      root.addEventListener("htmx:afterRequest", (event) => {
        if (!isResults(event)) return;
        clearTimeout(timer);
        root.querySelector("#changelist-search")?.classList.remove("busy");
        event.detail.target.classList.remove("is-loading");
        event.detail.target.removeAttribute("aria-busy");
      });
      const failed = (event) => {
        if (!isResults(event)) return;
        this.retryUrl = event.detail.pathInfo?.finalRequestPath || event.detail.pathInfo?.requestPath || "";
        this.failed = true;
      };
      root.addEventListener("htmx:responseError", failed);
      root.addEventListener("htmx:sendError", failed);
      root.addEventListener("htmx:afterSettle", () => this.update());
      this.update();
    },
    update() {
      const boxes = [...root.querySelectorAll(ROW_BOX)];
      this.count = boxes.filter((box) => box.checked).length;
      this.allOnPage = boxes.length > 0 && this.count === boxes.length;
      if (!this.allOnPage) this.across = false;
      boxes.forEach((box) => box.closest("tr")?.classList.toggle("sel", box.checked));
      root.querySelector("#result_list")?.classList.toggle("has-sel", this.count > 0);
      const toggle = root.querySelector("#action-toggle");
      if (toggle) {
        toggle.checked = this.allOnPage;
        toggle.indeterminate = this.count > 0 && !this.allOnPage;
      }
    },
    selectAcross() {
      this.across = true;
    },
    clear() {
      if (!this.count) return;
      root.querySelectorAll(ROW_BOX + ", #action-toggle").forEach((box) => {
        box.checked = false;
      });
      this.across = false;
      this.update();
    },
    retry() {
      if (!window.htmx || !this.retryUrl) return;
      window.htmx.ajax("GET", this.retryUrl, { target: `#${RESULTS}`, swap: "outerHTML" });
    },
  };
}

export function listSearch() {
  return {
    filled: false,
    init() {
      this.filled = Boolean(this.$root.querySelector("#searchbar")?.value);
    },
    typed() {
      this.filled = Boolean(this.$root.querySelector("#searchbar")?.value);
    },
    clear() {
      const input = this.$root.querySelector("#searchbar");
      if (!input) return;
      input.value = "";
      this.filled = false;
      input.dispatchEvent(new Event("search", { bubbles: true }));
      input.focus();
    },
  };
}

const MARKED = "td:not(.el-dt-menu):not(.el-dt-check):not(.el-dt-status), th[scope=row]";

function escapeRegExp(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// The search's words, marked in the rows' text (Stripe highlights the matching part).
export function markMatches(root = document) {
  const results = root.querySelector?.("#ui-results") || document.getElementById("ui-results");
  const table = results?.querySelector("#result_list");
  const words = (results?.dataset.query || "").split(/\s+/).filter((word) => word.length >= 2).map(escapeRegExp);
  if (!table || !words.length) return;
  const pattern = new RegExp(`(${words.join("|")})`, "gi");
  table.querySelectorAll(`tbody ${MARKED.split(", ").join(", tbody ")}`).forEach((cell) => {
    const walker = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const node of nodes) {
      const text = node.nodeValue;
      pattern.lastIndex = 0;
      if (!text || !pattern.test(text) || node.parentElement?.closest("mark, button, .el-row-menu")) continue;
      const parts = text.split(pattern);
      const fragment = document.createDocumentFragment();
      parts.forEach((part, index) => {
        if (!part) return;
        if (index % 2 === 1) {
          const mark = document.createElement("mark");
          mark.className = "el-hl";
          mark.textContent = part;
          fragment.appendChild(mark);
        } else {
          fragment.appendChild(document.createTextNode(part));
        }
      });
      node.replaceWith(fragment);
    }
  });
}

// The header's Export follows the list's current search, filters and view (the results carry its address).
function followExport() {
  const href = document.getElementById("ui-results")?.dataset.exportHref;
  const link = document.querySelector("a[data-ui-export]");
  if (href && link) link.setAttribute("href", href);
}

export function initMatches() {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => markMatches());
  else markMatches();
  document.addEventListener("htmx:afterSettle", () => {
    markMatches();
    followExport();
  });
}

export function notice() {
  return {
    shown: true,
    dismiss() {
      const key = this.$root.dataset.notice;
      this.shown = false;
      if (key) document.cookie = `ui-dismissed-${encodeURIComponent(key)}=1; path=/; max-age=31536000; samesite=lax`;
    },
  };
}

function edges(scroller) {
  const table = scroller.firstElementChild;
  if (!table) return;
  const fits = table.offsetWidth <= scroller.clientWidth + 1;
  scroller.classList.toggle("is-fit", fits);
  const start = fits ? 0 : Math.min(1, scroller.scrollLeft / 24);
  const end = fits ? 0 : Math.min(1, (scroller.scrollWidth - scroller.clientWidth - scroller.scrollLeft) / 24);
  scroller.style.setProperty("--dt-more-start", String(start));
  scroller.style.setProperty("--dt-more-end", String(Math.max(0, end)));
}

export function initTableEdges() {
  const watched = new WeakSet();
  const resized = new ResizeObserver((entries) => {
    entries.forEach((entry) => edges(entry.target.closest("[data-dt-scroll]") || entry.target));
  });
  // A new table is only watched: the observer's first report (after layout, before paint) places its edges, so a
  // swap never forces a layout of its own (afterSettle reading sizes cost ~28 ms on Customers).
  const scan = () => {
    document.querySelectorAll("[data-dt-scroll]").forEach((scroller) => {
      if (watched.has(scroller)) return;
      watched.add(scroller);
      resized.observe(scroller);
      if (scroller.firstElementChild) resized.observe(scroller.firstElementChild);
    });
  };
  let frame = 0;
  document.addEventListener(
    "scroll",
    (event) => {
      const scroller = event.target instanceof Element ? event.target : null;
      if (!scroller?.matches("[data-dt-scroll]") || frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        edges(scroller);
      });
    },
    { capture: true, passive: true },
  );
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", scan);
  else scan();
  document.addEventListener("htmx:afterSettle", scan);
}
