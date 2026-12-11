/* elDashboard (ui/dashboard/overview.html; DESIGN_SYSTEM.md §8 Overview): a person's dashboard of widgets.
 *
 * "+ Add" opens "Add charts" in R1's large dialog (containers.js: a link with data-ui-dialog); in it a card's click
 * toggles its tick (elDashCatalogue); Apply closes it and the grid loads again (saved("dashboard-grid")).
 *
 * "Edit" → "Done": every card gets a × and becomes a sortable handle. With the pointer: press and drag (the card
 * follows the pointer, a dashed place shows where it lands, the others make room). With the keys: Space picks the
 * focused card up, the arrows move it, Space drops it, Esc puts it back; each step is read out (the live region).
 * Every drop and removal is kept at once (LayoutView, mode "arrange"), so "Done" only leaves edit mode; Esc leaves it
 * too. Nothing animates with reduced motion. No library: pointer events and the DOM. Methods read the section kept
 * at init (`root`): Alpine's $root and $refs are found from the element the expression is on, so a card's × that
 * was just removed would find neither. */
import { reducedMotion } from "./common.js";

const SAVE_DELAY_MS = 250;
const DRAG_THRESHOLD = 4; // px the pointer moves before a press becomes a drag
const SHIFT_MS = 160;
const CELL = ".el-dash-grid > .el-dash-cell";

function format(template, values) {
  return (template || "").replace(/%\((\w+)\)s/g, (_match, name) => String(values[name] ?? ""));
}

// The others slide from where they were to where they are now (FLIP), after a DOM move.
function slide(cells, before) {
  if (reducedMotion()) return;
  cells.forEach((cell) => {
    const was = before.get(cell);
    if (!was) return;
    const now = cell.getBoundingClientRect();
    const dx = was.left - now.left;
    const dy = was.top - now.top;
    if (!dx && !dy) return;
    cell.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }], {
      duration: SHIFT_MS,
      easing: "cubic-bezier(0.2, 0, 0.1, 1)",
    });
  });
}

function rects(cells) {
  return new Map(cells.map((cell) => [cell, cell.getBoundingClientRect()]));
}

export function dashboard() {
  let root = null; // the section (overview.html), kept at init; its own refs are named dash* (nested components have theirs)
  const ref = (name) => root?.querySelector(`[x-ref="${name}"]`);
  return {
    editing: false,
    lifted: null, // the cell picked up with the keys
    liftedAt: -1,
    drag: null, // the pointer drag under way
    timer: 0,
    init() {
      this.listeners = {
        down: (event) => this.pointerDown(event),
        key: (event) => this.handleKey(event),
      };
      root = this.$root;
      root.addEventListener("pointerdown", this.listeners.down);
      root.addEventListener("keydown", this.listeners.key);
    },
    destroy() {
      this.endDrag(false);
    },
    cells() {
      return [...root.querySelectorAll(CELL)];
    },
    say(name, cell) {
      const live = ref("dashLive");
      if (!live) return;
      const cells = this.cells();
      const text = format(root.dataset[`label${name}`], {
        title: cell?.dataset.title || "",
        position: cells.indexOf(cell) + 1,
        count: cells.length,
      });
      live.textContent = "";
      window.setTimeout(() => {
        live.textContent = text;
      }, 30);
    },

    // --- Edit mode -----------------------------------------------------------------------------------------------
    edit() {
      this.editing = true;
      this.say("Editing");
      this.$nextTick(() => root.querySelector(`${CELL} .el-dash-handle`)?.focus({ preventScroll: true }));
    },
    done() {
      if (this.lifted) this.drop();
      this.editing = false;
      this.flush();
      this.$nextTick(() => ref("dashEdit")?.focus({ preventScroll: true }));
    },
    escape(event) {
      if (this.lifted || this.drag) return;
      if (!this.editing) return;
      event.preventDefault();
      this.done();
    },
    remove(event) {
      const cell = event.currentTarget.closest(".el-dash-cell");
      if (!cell) return;
      const cells = this.cells();
      const at = cells.indexOf(cell);
      const next = cells[at + 1] || cells[at - 1];
      this.say("Removed", cell);
      const before = rects(cells.filter((other) => other !== cell));
      cell.remove();
      slide(this.cells(), before);
      (next?.querySelector(".el-dash-handle") || ref("dashAdd") || ref("dashDone"))?.focus({ preventScroll: true });
      this.save(this.cells().length === 0);
    },

    // --- Keeping the arrangement ----------------------------------------------------------------------------------
    save(reload = false) {
      window.clearTimeout(this.timer);
      this.pending = true;
      this.reload = this.reload || reload;
      this.timer = window.setTimeout(() => this.flush(), SAVE_DELAY_MS);
    },
    flush() {
      window.clearTimeout(this.timer);
      if (!this.pending) return;
      this.pending = false;
      const reload = this.reload;
      this.reload = false;
      const widgets = this.cells().map((cell) => cell.dataset.widget);
      window.htmx
        ?.ajax("POST", root.dataset.layoutUrl, {
          source: root,
          swap: "none",
          values: { mode: "arrange", widgets },
        })
        .then(() => {
          if (reload) window.htmx.trigger(document.body, "ui-dashboard-changed");
        });
    },

    // --- Keys: Space picks up, the arrows move, Space drops, Esc puts back -----------------------------------------
    handleKey(event) {
      const handle = event.target.closest?.(".el-dash-handle");
      if (!handle || !this.editing) return;
      const cell = handle.closest(".el-dash-cell");
      if (event.key === " " || event.key === "Enter") {
        event.preventDefault();
        if (this.lifted === cell) this.drop();
        else this.lift(cell);
      } else if (this.lifted === cell && event.key.startsWith("Arrow")) {
        event.preventDefault();
        this.step(cell, event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 1);
      } else if (this.lifted === cell && event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        this.putBack();
      }
    },
    lift(cell) {
      if (this.lifted) this.drop();
      this.lifted = cell;
      this.liftedAt = this.cells().indexOf(cell);
      cell.classList.add("is-lifted");
      cell.querySelector(".el-dash-handle")?.setAttribute("aria-pressed", "true");
      this.say("Picked", cell);
    },
    step(cell, by) {
      const cells = this.cells();
      const target = cells[cells.indexOf(cell) + by];
      if (!target) return;
      const before = rects(cells);
      target.insertAdjacentElement(by < 0 ? "beforebegin" : "afterend", cell);
      slide(this.cells(), before);
      cell.querySelector(".el-dash-handle")?.focus({ preventScroll: false });
      this.say("Moved", cell);
    },
    drop() {
      const cell = this.lifted;
      if (!cell) return;
      this.lifted = null;
      cell.classList.remove("is-lifted");
      cell.querySelector(".el-dash-handle")?.removeAttribute("aria-pressed");
      this.say("Dropped", cell);
      if (this.cells().indexOf(cell) !== this.liftedAt) this.save();
    },
    putBack() {
      const cell = this.lifted;
      if (!cell) return;
      const others = this.cells().filter((other) => other !== cell);
      const before = rects(this.cells());
      const anchor = others[this.liftedAt];
      if (anchor) anchor.insertAdjacentElement("beforebegin", cell);
      else cell.parentElement.append(cell);
      slide(this.cells(), before);
      cell.querySelector(".el-dash-handle")?.focus({ preventScroll: true });
      this.lifted = null;
      cell.classList.remove("is-lifted");
      cell.querySelector(".el-dash-handle")?.removeAttribute("aria-pressed");
      this.say("Cancelled", cell);
    },

    // --- The pointer: press, drag, drop ----------------------------------------------------------------------------
    pointerDown(event) {
      const handle = event.target.closest?.(".el-dash-handle");
      if (!handle || !this.editing || event.button !== 0 || this.drag) return;
      const cell = handle.closest(".el-dash-cell");
      this.drag = { cell, handle, id: event.pointerId, x: event.clientX, y: event.clientY, moving: false };
      const move = (e) => this.pointerMove(e);
      const up = (e) => this.pointerUp(e);
      const cancel = () => this.endDrag(false);
      const key = (e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          this.endDrag(false);
        }
      };
      this.drag.listeners = { move, up, cancel, key };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
      window.addEventListener("pointercancel", cancel);
      window.addEventListener("keydown", key, true);
    },
    pointerMove(event) {
      const drag = this.drag;
      if (!drag || event.pointerId !== drag.id) return;
      if (!drag.moving) {
        if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < DRAG_THRESHOLD) return;
        this.startDrag(event);
      }
      event.preventDefault();
      const { cell, offsetX, offsetY } = drag;
      cell.style.left = `${event.clientX - offsetX}px`;
      cell.style.top = `${event.clientY - offsetY}px`;
      const over = document.elementFromPoint(event.clientX, event.clientY)?.closest?.(CELL);
      if (!over || over === cell || over === drag.place) return;
      const cells = this.cells().filter((other) => other !== cell);
      const before = rects(cells.concat(drag.place));
      const placeAt = [...drag.place.parentElement.children].indexOf(drag.place);
      const overAt = [...over.parentElement.children].indexOf(over);
      over.insertAdjacentElement(placeAt < overAt ? "afterend" : "beforebegin", drag.place);
      slide(cells, before);
    },
    startDrag(event) {
      const drag = this.drag;
      const { cell } = drag;
      const box = cell.getBoundingClientRect();
      drag.moving = true;
      drag.from = this.cells().indexOf(cell);
      drag.offsetX = event.clientX - box.left;
      drag.offsetY = event.clientY - box.top;
      const place = document.createElement("li");
      place.className = `${cell.className} el-dash-place`;
      place.classList.remove("is-dragging");
      place.style.height = `${box.height}px`;
      place.setAttribute("aria-hidden", "true");
      cell.insertAdjacentElement("beforebegin", place);
      drag.place = place;
      cell.classList.add("is-dragging");
      cell.style.width = `${box.width}px`;
      cell.style.height = `${box.height}px`;
      cell.style.left = `${box.left}px`;
      cell.style.top = `${box.top}px`;
      drag.handle.setPointerCapture?.(drag.id);
    },
    pointerUp(event) {
      if (!this.drag || event.pointerId !== this.drag.id) return;
      this.endDrag(true);
    },
    endDrag(keep) {
      const drag = this.drag;
      if (!drag) return;
      this.drag = null;
      const { move, up, cancel, key } = drag.listeners;
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("keydown", key, true);
      if (!drag.moving) return;
      const { cell, place } = drag;
      if (keep) {
        place.insertAdjacentElement("beforebegin", cell);
      } else {
        const others = this.cells().filter((other) => other !== cell);
        const anchor = others[drag.from];
        if (anchor) anchor.insertAdjacentElement("beforebegin", cell);
        else place.parentElement.append(cell);
      }
      place.remove();
      cell.classList.remove("is-dragging");
      ["width", "height", "left", "top"].forEach((name) => cell.style.removeProperty(name));
      if (keep) {
        this.say("Dropped", cell);
        if (this.cells().indexOf(cell) !== drag.from) this.save();
      } else {
        this.say("Cancelled", cell);
      }
    },
  };
}

/* elDashCatalogue (catalogue.html): a card's click anywhere toggles its tick (the tick itself toggles natively). */
export function dashCatalogue() {
  return {
    pick(event) {
      if (event.target.closest?.("input, label")) return;
      event.currentTarget.querySelector("input[type=checkbox]")?.click();
    },
  };
}
