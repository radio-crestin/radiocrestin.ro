/* The record page (ui/admin/detail_form.html, themes/base/templates/ui/record/; themes/dashboard/DESIGN_SYSTEM.md §8 Detail, §9).
 *
 *   elNoteComposer   "+ Add note" opens the composer above the timeline (the button off while it is open), the
 *                    cursor in it; Esc or Cancel closes it and puts the focus back on the button; ⌘/Ctrl+Enter
 *                    adds the note; "Add note" is off until there is text. The key hint says ⌘ on a Mac.
 *   elMetadataForm   the metadata dialog's rows: "+ Add another item" adds an empty one (the formset's empty
 *                    form, numbered), the bin empties a row and hides it; Save is off until something changed.
 *   initTimes()      a date with a dotted underline (.el-time) shows its "Time conversion" on hover or focus: the
 *                    project's zone and UTC from the server, and this computer's when it is another zone. One
 *                    popover on <body>, so a scrolling table never cuts it.
 *   initShortcuts()  an action's key (data-ui-shortcut="e", shown on its button) runs it: never while typing,
 *                    with a modifier, or under a dialog or drawer.
 */
const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
const GAP = 8;

function markModKeys(root) {
  if (!MAC) return;
  root.querySelectorAll(".js-mod").forEach((el) => {
    el.textContent = "⌘";
  });
}

export function noteComposer(startOpen) {
  return {
    composing: Boolean(startOpen),
    text: "",
    init() {
      markModKeys(this.$root);
      this.text = this.$refs.body?.value || "";
      if (this.composing) this.$nextTick(() => this.$refs.body?.focus());
    },
    get empty() {
      return !this.text.trim();
    },
    open() {
      this.composing = true;
      this.$nextTick(() => this.$refs.body?.focus());
    },
    cancel() {
      this.composing = false;
      this.text = "";
      this.$nextTick(() => this.$refs.opener?.focus());
    },
    submit() {
      if (!this.empty) this.$refs.form?.requestSubmit();
    },
  };
}

export function metadataForm() {
  let opened = "";
  return {
    init() {
      opened = this.state();
      this.$root.closest("form")?.addEventListener("input", () => this.refresh());
      this.refresh();
    },
    state() {
      const fields = [...this.$root.querySelectorAll("[data-meta-row]:not([hidden]) :is(input, textarea)")];
      return JSON.stringify(fields.map((field) => field.value.trim()).filter(Boolean));
    },
    refresh() {
      const save = this.$root.closest("form")?.querySelector("[data-ui-submit]");
      if (save) save.disabled = this.state() === opened;
    },
    add() {
      const total = this.$root.querySelector('input[name$="-TOTAL_FORMS"]');
      const index = String(Number(total.value));
      const row = this.$refs.empty.content.firstElementChild.cloneNode(true);
      row.querySelectorAll("[name], [id], [for]").forEach((element) => {
        for (const name of ["name", "id", "for"]) {
          const value = element.getAttribute(name);
          if (value) element.setAttribute(name, value.replaceAll("__prefix__", index));
        }
      });
      this.$refs.rows.append(row);
      total.value = String(Number(index) + 1);
      this.$refs.rows.lastElementChild?.querySelector("input")?.focus();
      this.refresh();
    },
    remove(event) {
      const row = event.target.closest("[data-meta-row]");
      if (!row) return;
      row.querySelectorAll("input, textarea").forEach((field) => {
        field.value = "";
      });
      row.hidden = true;
      this.refresh();
    },
  };
}

// --- Time conversion --------------------------------------------------------------------------------------------

let popover = null;
let shownFor = null;

function popoverElement() {
  if (!popover) {
    popover = document.createElement("div");
    popover.className = "el-time-popover";
    popover.setAttribute("role", "tooltip");
    popover.id = "ui-time-popover";
    document.body.append(popover);
  }
  return popover;
}

function browserRow(time, source) {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (!zone || zone === source.dataset.zone || zone === "UTC") return null;
  const at = new Date(time.getAttribute("datetime"));
  const lang = document.documentElement.lang || undefined;
  const row = document.createDocumentFragment();
  const cells = [
    `${zone} · ${source.dataset.browser}`,
    at.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" }),
    at.toLocaleDateString(lang, { day: "numeric", month: "short", year: "numeric" }),
  ];
  cells.forEach((text) => {
    const cell = document.createElement("span");
    cell.textContent = text;
    row.append(cell);
  });
  return row;
}

function showTime(time) {
  const source = time.querySelector(".el-time-pop");
  if (!source) return;
  const pop = popoverElement();
  pop.replaceChildren(...[...source.childNodes].map((node) => node.cloneNode(true)));
  const extra = browserRow(time, source);
  if (extra) pop.append(extra);
  pop.classList.add("show");
  const box = time.getBoundingClientRect();
  const width = pop.offsetWidth;
  const height = pop.offsetHeight;
  const below = box.bottom + GAP + height < window.innerHeight;
  const left = Math.min(Math.max(GAP, box.left + box.width / 2 - width / 2), window.innerWidth - width - GAP);
  pop.style.left = `${Math.round(left)}px`;
  pop.style.top = `${Math.round(below ? box.bottom + GAP : box.top - GAP - height)}px`;
  time.setAttribute("aria-describedby", pop.id);
  shownFor = time;
}

function hideTime() {
  if (shownFor) shownFor.removeAttribute("aria-describedby");
  shownFor = null;
  popover?.classList.remove("show");
}

export function initTimes() {
  document.addEventListener("pointerover", (event) => {
    if (event.pointerType === "touch") return;
    const time = event.target.closest?.(".el-time");
    if (time && time !== shownFor) showTime(time);
    else if (!time && shownFor) hideTime();
  });
  document.addEventListener("focusin", (event) => {
    const time = event.target.closest?.(".el-time");
    if (time) showTime(time);
  });
  document.addEventListener("focusout", (event) => {
    if (event.target.closest?.(".el-time")) hideTime();
  });
  document.addEventListener("click", (event) => {
    const time = event.target.closest?.(".el-time");
    if (time && time !== shownFor) showTime(time); // a tap on a phone
    else hideTime();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hideTime();
  });
  window.addEventListener("scroll", hideTime, { passive: true, capture: true });
}

// --- Action shortcuts -------------------------------------------------------------------------------------------

function typing(element) {
  return Boolean(element?.closest?.("input, textarea, select, [contenteditable]:not([contenteditable='false'])"));
}

// A dialog, a drawer or a menu on screen (the page's own modal shells stay in the DOM, hidden).
function layerOpen() {
  return [...document.querySelectorAll('[aria-modal="true"], dialog[open], [role="menu"]')].some(visible);
}

function visible(element) {
  return element.offsetParent !== null || element.getClientRects().length > 0;
}

export function initShortcuts() {
  document.addEventListener("keydown", (event) => {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || event.key.length !== 1) return;
    if (typing(event.target) || typing(document.activeElement) || layerOpen()) return;
    const key = event.key.toLowerCase();
    // A button on screen first, else the same action in the closed "More actions" menu.
    const found = [...document.querySelectorAll(`.el-record-head [data-ui-shortcut="${CSS.escape(key)}"]`)];
    const action = found.find(visible) || found[0];
    if (!action || action.getAttribute("aria-disabled") === "true") return;
    event.preventDefault();
    action.click();
  });
}
