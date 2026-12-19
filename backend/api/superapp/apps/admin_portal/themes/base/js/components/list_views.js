/* elViews (themes/base/templates/ui/list/views.html; ui/list_views.py): the list's saved views.
 * - "+ Save as" turns into "Name your view" with Cancel and Save (Save waits for a name; Esc cancels); htmx posts it
 *   and the list moves to the new view (HX-Location).
 * - "⋯": the person's own views can be renamed in place or deleted (a first click asks "Delete?", a second deletes).
 * - Their own tabs drag into another order with the mouse (HTML drag and drop, no library) or the keyboard (Alt + ← / →
 *   on a focused tab); the order is posted at once (204) and said to screen readers. */
function csrf(root) {
  return root.querySelector("input[name=csrfmiddlewaretoken]")?.value || "";
}

export function postOrder(root, url, field, names) {
  const body = new URLSearchParams();
  body.set(field, "order");
  for (const name of names) body.append("pk", name);
  return fetch(url, {
    method: "POST",
    body,
    credentials: "same-origin",
    headers: { "X-CSRFToken": csrf(root), "Content-Type": "application/x-www-form-urlencoded" },
  });
}

// One row of draggable items (tabs or table settings' columns): drag with the mouse, Alt + arrows on the keyboard.
export function sortable(container, { item, handleKey, axis, onChange, announce }) {
  let dragged = null;
  const items = () => [...container.querySelectorAll(item)];
  container.addEventListener("dragstart", (event) => {
    const target = event.target.closest?.(item);
    if (!target || target.getAttribute("draggable") !== "true") return;
    dragged = target;
    target.classList.add("is-dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", target.dataset.pk || target.dataset.col || "");
  });
  container.addEventListener("dragover", (event) => {
    if (!dragged) return;
    const over = event.target.closest?.(item);
    if (!over || over === dragged || over.getAttribute("draggable") !== "true") return;
    event.preventDefault();
    const box = over.getBoundingClientRect();
    const after = axis === "x" ? event.clientX > box.left + box.width / 2 : event.clientY > box.top + box.height / 2;
    over.parentNode.insertBefore(dragged, after ? over.nextSibling : over);
  });
  container.addEventListener("drop", (event) => {
    if (dragged) event.preventDefault();
  });
  container.addEventListener("dragend", () => {
    if (!dragged) return;
    dragged.classList.remove("is-dragging");
    dragged = null;
    onChange(items());
  });
  container.addEventListener("keydown", (event) => {
    if (!event.altKey) return;
    const back = axis === "x" ? "ArrowLeft" : "ArrowUp";
    const forward = axis === "x" ? "ArrowRight" : "ArrowDown";
    if (event.key !== back && event.key !== forward) return;
    const target = event.target.closest?.(item);
    if (!target || target.getAttribute("draggable") !== "true" || !handleKey(event.target)) return;
    event.preventDefault();
    const sibling = event.key === back ? target.previousElementSibling : target.nextElementSibling;
    if (!sibling || sibling.getAttribute("draggable") !== "true") return;
    target.parentNode.insertBefore(target, event.key === back ? sibling : sibling.nextSibling);
    event.target.focus();
    announce(target);
    onChange(items());
  });
}

// Said to screen readers by the list's live region (ui/admin/change_list.html).
export function say(text) {
  const region = document.getElementById("ui-list-live");
  if (region) region.textContent = text;
}

// A row that scrolls sideways (the view tabs): data-fade names the edges that hide more ("start", "end" or both),
// which the CSS fades out; the current tab is scrolled into sight.
export function edgeFade(scroller) {
  const update = () => {
    const hidden = scroller.scrollWidth - scroller.clientWidth;
    const sides = [];
    if (scroller.scrollLeft > 1) sides.push("start");
    if (scroller.scrollLeft < hidden - 1) sides.push("end");
    if (sides.length) scroller.dataset.fade = sides.join(" ");
    else delete scroller.dataset.fade;
  };
  const current = scroller.querySelector('[aria-current="page"]');
  if (current) {
    const box = scroller.getBoundingClientRect();
    const tab = current.getBoundingClientRect();
    if (tab.right > box.right) scroller.scrollLeft += tab.right - box.right + 40;
  }
  scroller.addEventListener("scroll", update, { passive: true });
  const observer = new ResizeObserver(update);
  observer.observe(scroller);
  for (const tab of scroller.children) observer.observe(tab);
  update();
  return observer;
}

const fades = new WeakMap(); // root → its edgeFade observer (kept out of Alpine's reactive state)

export function views() {
  return {
    naming: false,
    named: false,
    renaming: null, // the pk of the view being renamed
    confirming: null, // the pk of the view whose Delete asks "Delete?"
    init() {
      const tabs = this.$refs.tabs;
      if (!tabs) return;
      fades.set(this.$root, edgeFade(tabs));
      tabs.addEventListener("click", (event) => {
        // A drag that ends on its own tab is no click.
        if (event.target.closest(".is-dragging")) event.preventDefault();
      });
      sortable(tabs, {
        item: ".el-vtab",
        axis: "x",
        handleKey: (el) => el.classList.contains("el-vtab"),
        announce: (tab) => say(`${this.$root.dataset.moved || ""}: ${tab.textContent.trim()}`),
        onChange: (all) => {
          const own = all.filter((tab) => tab.dataset.pk).map((tab) => tab.dataset.pk);
          postOrder(this.$root, window.location.pathname + window.location.search, "_ui_view", own);
        },
      });
    },
    destroy() {
      fades.get(this.$root)?.disconnect();
      fades.delete(this.$root);
    },
    startNaming() {
      this.naming = true;
      this.$nextTick(() => this.$refs.name?.focus());
    },
    cancelNaming() {
      this.naming = false;
      this.named = false;
      if (this.$refs.name) this.$refs.name.value = "";
    },
    typed(event) {
      this.named = event.target.value.trim() !== "";
    },
    isRenaming(pk) {
      return this.renaming === pk;
    },
    startRename(pk) {
      this.renaming = pk;
      this.$nextTick(() => {
        const input = this.$root.querySelector(`[data-rename="${pk}"]`);
        input?.focus();
        input?.select();
      });
    },
    stopRename() {
      this.renaming = null;
    },
    isConfirming(pk) {
      return this.confirming === pk;
    },
    confirmDelete(event, pk) {
      if (this.confirming === pk) return; // the second click submits
      event.preventDefault();
      this.confirming = pk;
    },
  };
}
