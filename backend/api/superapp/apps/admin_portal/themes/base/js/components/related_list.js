/* elRelatedList (ui/record/table_module.html, ui/related_lists.py; DESIGN_SYSTEM.md §8 Detail): a record page's
 * related list kept in an order of its own, and its ticked rows.
 *
 * - Order: a row's handle (button[data-grip]) drags it: mouse, touch or pen (pointer events; the handle takes the
 *   touch, so the page doesn't scroll under the finger, and scrolls by itself near the window's top and bottom); the
 *   rows it passes slide out of its way. With the focus on a handle, ↑ / ↓ move the row one place, Home / End to the
 *   top or the bottom; every move is said to screen readers (#ui-record-live, ui/admin/detail_form.html). While the
 *   order differs from the saved one, the bar offers Cancel (the saved order again) and "Save order": the rows' keys,
 *   top to bottom, in one POST (the form's hidden "order", a JSON list; htmx). Meanwhile the form counts as unsaved
 *   changes (data-dirty-guard + data-dirty: leaving the page asks first, dirty_form.js) and "Add" waits. Once saved,
 *   the page re-renders its content (ui:saved) and the focus goes back to the moved row's handle (else the list's
 *   title); a failed save keeps the new order and says so in the bar.
 * - Selection (`remove`): a box per row and one for all (mixed while some are ticked); the bar says "2 selected",
 *   "Remove" opens its dialog for the ticked rows (?rows=…; containers.js), ✕ or Esc unticks (not the Esc that closes
 *   a dialog: its Cancel keeps them ticked).
 * Motion: the rows slide in 160 ms (--ease-ui); nothing slides with reduced motion. */
import { reducedMotion } from "./common.js";
import { hideTip } from "./tooltip.js";

const EDGE = 72; // px from the window's top (below the top bar) or bottom where a drag scrolls the page
const STEP = 18; // px per frame at the very edge, at first
const FASTER = 400; // ms at the edge for each STEP more, up to four: a long list goes by quickly
const SLIDE = { duration: 160, easing: "cubic-bezier(0.2, 0, 0.1, 1)" };
const RELEASE = "ui-dirty-release"; // dirty_form.js: the person chose to leave the page
const KEYS = { ArrowUp: -1, ArrowDown: 1, Home: -Infinity, End: Infinity };
let refocus = null; // { key, row }: what gets the focus once a save re-rendered the page

const middle = (row) => row.offsetTop + row.offsetHeight / 2;

function slide(row, from) {
  if (!from || reducedMotion()) return;
  row.getAnimations().forEach((animation) => animation.cancel());
  row.animate([{ transform: `translateY(${from}px)` }, { transform: "translateY(0)" }], SLIDE);
}

/* Changes the rows' order and slides each one from where it was to where it is now. */
function rearrange(body, change) {
  const rows = [...body.children];
  const before = new Map(rows.map((row) => [row, row.offsetTop]));
  change();
  rows.forEach((row) => slide(row, before.get(row) - row.offsetTop));
}

function topBarBottom() {
  return Math.max(document.getElementById("ui-top")?.getBoundingClientRect().bottom ?? 0, 0);
}

/* A row dragged by its handle until the pointer lets go; `dropped(row)` after. */
function drag(event, row, dropped) {
  const grip = event.target.closest("[data-grip]");
  const body = row.parentElement;
  const pointer = event.pointerId;
  const start = event.clientY + window.scrollY;
  let y = event.clientY;
  let shift = 0; // how far the row's own place moved, as the rows it passed went past it
  let frame = 0;
  const offset = () => y + window.scrollY - start - shift; // from the row's own place to the pointer's
  // Where the row is drawn: under the pointer, never past the first or the last row.
  const drawn = () => {
    const first = body.firstElementChild;
    const last = body.lastElementChild;
    const lowest = first.offsetTop - row.offsetTop;
    const highest = last.offsetTop + last.offsetHeight - row.offsetTop - row.offsetHeight;
    return Math.min(highest, Math.max(lowest, offset()));
  };
  const follow = () => {
    const centre = middle(row) + offset();
    for (let next = row.nextElementSibling; next && centre > middle(next); next = row.nextElementSibling) {
      row.before(next);
      shift += next.offsetHeight;
      slide(next, row.offsetHeight);
    }
    for (let prev = row.previousElementSibling; prev && centre < middle(prev); prev = row.previousElementSibling) {
      row.after(prev);
      shift -= prev.offsetHeight;
      slide(prev, -row.offsetHeight);
    }
    row.style.transform = `translateY(${drawn()}px)`;
  };
  // Near the window's top or bottom the page scrolls while the list goes on that way: faster nearer the edge, and
  // faster the longer the pointer stays there.
  let edgeSince = 0;
  const scroll = (now) => {
    const bar = topBarBottom();
    const top = bar + EDGE;
    const bottom = window.innerHeight - EDGE;
    const list = body.getBoundingClientRect();
    let speed = 0;
    if (y < top && list.top < bar) speed = -Math.min(1, (top - y) / EDGE);
    else if (y > bottom && list.bottom > window.innerHeight) speed = Math.min(1, (y - bottom) / EDGE);
    if (speed) {
      edgeSince = edgeSince || now;
      window.scrollBy(0, speed * STEP * Math.min(4, 1 + (now - edgeSince) / FASTER));
      follow();
    } else {
      edgeSince = 0;
    }
    frame = requestAnimationFrame(scroll);
  };
  const move = (moved) => {
    if (moved.pointerId !== pointer) return;
    y = moved.clientY;
    hideTip();
    follow();
  };
  const end = () => {
    cancelAnimationFrame(frame);
    grip.removeEventListener("pointermove", move);
    grip.removeEventListener("pointerup", end);
    grip.removeEventListener("pointercancel", end);
    grip.removeEventListener("lostpointercapture", end);
    window.removeEventListener("scroll", follow);
    const from = drawn();
    row.style.transform = "";
    row.classList.remove("is-dragging");
    body.classList.remove("is-sorting");
    slide(row, from);
    dropped(row);
  };
  grip.setPointerCapture(pointer);
  if (event.pointerType !== "touch") grip.focus({ preventScroll: true }); // the keys go on from here
  row.classList.add("is-dragging");
  body.classList.add("is-sorting");
  grip.addEventListener("pointermove", move);
  grip.addEventListener("pointerup", end);
  grip.addEventListener("pointercancel", end);
  grip.addEventListener("lostpointercapture", end);
  window.addEventListener("scroll", follow, { passive: true });
  frame = requestAnimationFrame(scroll);
}

function say(text) {
  const live = document.getElementById("ui-record-live");
  if (!live) return;
  live.textContent = "";
  requestAnimationFrame(() => { live.textContent = text; }); // the same words twice are said twice
}

export function relatedList() {
  let root = null; // not reactive data: Alpine would wrap the elements
  let body = null;
  let saved = [];
  let lastMoved = "";
  const released = () => root?.querySelector("[data-dirty-guard]")?.removeAttribute("data-dirty");
  return {
    dirty: false,
    saving: false,
    failed: false,
    count: 0,
    selection: "", // the ticked rows' query (?rows=…)
    get shown() {
      return this.dirty || this.count > 0;
    },
    get barLabel() {
      if (this.dirty) return this.failed ? root.dataset.failed : root.dataset.unsaved;
      return `${this.count} ${root.dataset.selected}`;
    },
    get waitTip() {
      return this.dirty ? root.dataset.wait : null;
    },
    get removeUrl() {
      const form = root.querySelector(`#ui-${root.dataset.key}-remove`);
      return form ? `${form.getAttribute("action")}?${this.selection}` : "";
    },
    init() {
      root = this.$root;
      body = this.$refs.rows;
      if (!body) return;
      saved = this.order();
      body.addEventListener("pointerdown", (event) => {
        const grip = event.target.closest?.("[data-grip]");
        if (!grip || (event.pointerType === "mouse" && event.button !== 0) || this.saving) return;
        event.preventDefault();
        const row = grip.closest("tr");
        drag(event, row, () => this.moved(row));
      });
      body.addEventListener("keydown", (event) => this.key(event));
      const form = this.$refs.orderForm;
      if (form) {
        form.addEventListener("htmx:afterRequest", (event) => this.afterSave(event));
        form.addEventListener("htmx:sendError", () => this.afterSave({ detail: { successful: false } }));
      }
      window.addEventListener(RELEASE, released);
      this.update();
      this.$nextTick(() => this.focusAgain());
    },
    destroy() {
      window.removeEventListener(RELEASE, released);
    },
    order() {
      return [...body.children].map((row) => row.dataset.row);
    },
    // --- order
    key(event) {
      const grip = event.target.closest?.("[data-grip]");
      if (!grip || !(event.key in KEYS) || event.altKey || event.ctrlKey || event.metaKey || this.saving) return;
      event.preventDefault();
      const row = grip.closest("tr");
      const rows = [...body.children];
      const from = rows.indexOf(row);
      const to = Math.max(0, Math.min(rows.length - 1, from + KEYS[event.key]));
      if (to === from) return;
      rearrange(body, () => (to < from ? rows[to].before(row) : rows[to].after(row)));
      grip.focus(); // a row moved in the document loses the focus
      hideTip(); // it was placed under the row's old place
      this.moved(row);
    },
    moved(row) {
      const now = this.order();
      lastMoved = row.dataset.row;
      this.setDirty(now.join("\u0000") !== saved.join("\u0000"));
      const words = root.dataset.moved || "";
      say(words.replace("{name}", row.dataset.name || "").replace("{position}", String(now.indexOf(lastMoved) + 1))
        .replace("{count}", String(now.length)));
    },
    setDirty(dirty) {
      const form = this.$refs.orderForm;
      if (dirty && !this.dirty && form) form.dataset.dirtyUrl = window.location.href; // where Back comes back to
      this.dirty = dirty;
      this.failed = false;
      form?.toggleAttribute("data-dirty", dirty);
    },
    cancelOrder() {
      rearrange(body, () => {
        const rows = new Map([...body.children].map((row) => [row.dataset.row, row]));
        saved.forEach((key) => body.append(rows.get(key)));
      });
      this.setDirty(false);
      this.$nextTick(() => root.querySelector("h2[tabindex]")?.focus());
    },
    saveOrder() {
      if (this.saving) return;
      this.$refs.order.value = JSON.stringify(this.order());
      this.saving = true;
      this.failed = false;
      refocus = { key: root.dataset.key, row: lastMoved };
      this.$refs.orderForm.requestSubmit();
    },
    afterSave(event) {
      this.saving = false;
      if (!event.detail.successful) {
        this.failed = true;
        refocus = null;
        return;
      }
      saved = this.order();
      this.setDirty(false);
      say(root.dataset.saved || "");
    },
    focusAgain() {
      if (!refocus || refocus.key !== root.dataset.key) return;
      const row = [...body.children].find((each) => each.dataset.row === refocus.row);
      refocus = null;
      (row?.querySelector("[data-grip]") || root.querySelector("h2[tabindex]"))?.focus({ preventScroll: true });
    },
    // --- selection
    boxes() {
      return [...body.querySelectorAll("input[type=checkbox][name=rows]")];
    },
    update() {
      const boxes = this.boxes();
      const ticked = boxes.filter((box) => box.checked);
      this.count = ticked.length;
      this.selection = String(new URLSearchParams(ticked.map((box) => ["rows", box.value])));
      boxes.forEach((box) => box.closest("tr").classList.toggle("sel", box.checked));
      const all = this.$refs.all;
      if (all) {
        all.checked = boxes.length > 0 && this.count === boxes.length;
        all.indeterminate = this.count > 0 && this.count < boxes.length;
      }
    },
    selectAll(on) {
      this.boxes().forEach((box) => { box.checked = on; });
      this.update();
    },
    clear() {
      this.selectAll(false);
    },
    escape(event) {
      if (event.defaultPrevented || !this.count || this.dirty) return;
      this.clear();
    },
  };
}
