/* Unsaved changes (DESIGN_SYSTEM.md §9 "Dirty form"): a form that knows it was changed, and a guard that asks before
 * the page is left with such a form.
 *
 * elDirtyForm, on <form data-dirty-guard x-data="elDirtyForm"> (or any element holding fields): compares its fields
 * with what they held when it started. While they differ the root has data-dirty and its [data-dirty-save] and
 * [data-dirty-cancel] buttons are enabled (disabled while nothing changed). Cancel (a [data-dirty-cancel] click, or the
 * form's reset) puts the starting values back and tells widgets so (input and change events). A root marked
 * data-dirty-start came back with errors: it counts as changed from the start, and when it took the place of the same
 * form (an htmx swap of the same id) Cancel goes back to that form's starting values, the saved ones. A 400 answer to
 * a guarded form's own htmx request is its form with the errors: it is swapped in (htmx leaves 4xx out by default).
 * Cancel also hides what the errors said ([data-dirty-errors]) and clears aria-invalid.
 *
 * The guard (initLeaveGuard, once): while a guarded form on the page has changes, a link click (boosted ones and the
 * sidebar's too), another form's submit that loads a page, an htmx request that replaces the page's content and Back
 * (htmx's history) first ask in ui/components/leave_guard.html's dialog: "Resume editing" stays, "Leave page" goes on
 * (and the forms count as unchanged from then on). Reloading or closing the tab gets the browser's own question
 * (beforeunload). A link or form marked data-dirty-skip is never asked about.
 *
 * For a component of its own (an edit drawer closing): confirmLeave(scope) resolves true when nothing inside scope
 * (default: the page) has changes or the person chose to leave, false when they resume editing; isDirty(scope).
 * confirmLeave(scope, "ui-container-guard") asks in another <dialog> of the same kind (the containers' "Your progress
 * will be lost", ui/containers/host.html); a page without leave_guard.html asks in that one too. */

const CONTROLS = "input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]):not([type=image]), select, textarea";
const HTMX_VERBS = "[hx-get],[hx-post],[hx-put],[hx-patch],[hx-delete],[data-hx-get],[data-hx-post],[data-hx-put],[data-hx-patch],[data-hx-delete]";
const RELEASE = "ui-dirty-release";
const kept = new Map(); // a guarded form's starting values, by its id, while an answer with errors takes its place
let proceeding = false; // the person chose to leave: let this navigation through
let submittingItself = false; // a guarded form posting the page itself (no htmx): the page unloads on purpose

function valueOf(field) {
  if (field.type === "checkbox" || field.type === "radio") return field.checked;
  if (field.multiple) return [...field.selectedOptions].map((option) => option.value).join("\u0000");
  return field.value;
}

function setValue(field, value) {
  if (field.type === "checkbox" || field.type === "radio") field.checked = value;
  else if (field.type === "file") field.value = "";
  else if (field.multiple) {
    const chosen = new Set(value.split("\u0000"));
    [...field.options].forEach((option) => { option.selected = chosen.has(option.value); });
  } else field.value = value;
}

/* The root's named fields, each under a key that outlives a swap (name, a box's value, its place among namesakes). */
function fields(root) {
  const found = new Map();
  const seen = {};
  const all = root instanceof HTMLFormElement ? [...root.elements].filter((el) => el.matches(CONTROLS)) : [...root.querySelectorAll(CONTROLS)];
  for (const field of all) {
    if (!field.name) continue;
    let key = field.type === "checkbox" || field.type === "radio" ? `${field.name}=${field.value}` : field.name;
    seen[key] = (seen[key] || 0) + 1;
    if (seen[key] > 1) key = `${key}#${seen[key]}`;
    found.set(key, field);
  }
  return found;
}

function snapshot(root) {
  const values = {};
  fields(root).forEach((field, key) => { values[key] = valueOf(field); });
  return values;
}

function differs(root, start) {
  for (const [key, field] of fields(root)) {
    if (key in start && start[key] !== valueOf(field)) return true;
  }
  return false;
}

/* Back to the starting values; the fields that change tell their widgets (the searchable select, show-when). */
function restore(root, start) {
  const changed = [];
  fields(root).forEach((field, key) => {
    if (key in start && start[key] !== valueOf(field)) {
      setValue(field, start[key]);
      changed.push(field);
    }
  });
  changed.forEach((field) => {
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(new Event("change", { bubbles: true }));
  });
}

export function dirtyForm() {
  let start = {};
  let root = null; // not reactive data: Alpine would wrap the element
  let release = null;
  return {
    dirty: false,
    released: false, // the person chose to leave: unchanged until the next edit
    forced: false, // came back with errors and nothing to go back to: changed until Cancel
    init() {
      root = this.$root;
      const marked = root.hasAttribute("data-dirty-start");
      const saved = marked && root.id ? kept.get(root.id) : null;
      if (root.id) kept.delete(root.id);
      start = saved || snapshot(root);
      this.forced = marked && !saved;
      const edited = () => {
        this.released = false;
        this.check();
      };
      root.addEventListener("input", edited);
      root.addEventListener("change", edited);
      root.addEventListener("reset", (event) => {
        event.preventDefault();
        this.cancel();
      });
      root.addEventListener("click", (event) => {
        if (event.target.closest?.("[data-dirty-cancel]")?.type === "button") this.cancel();
      });
      root.addEventListener("htmx:beforeSwap", (event) => {
        if (event.detail.target !== root || event.detail.xhr?.status !== 400) return;
        if (root.id) kept.set(root.id, start); // the answer with errors replaces this form: keep where it started
        event.detail.shouldSwap = true;
        event.detail.isError = false;
      });
      release = (event) => {
        if (!event.detail || event.detail.contains(root)) {
          this.released = true;
          this.check();
        }
      };
      window.addEventListener(RELEASE, release);
      this.check();
    },
    destroy() {
      window.removeEventListener(RELEASE, release);
    },
    check() {
      const dirty = !this.released && (this.forced || differs(root, start));
      if (dirty && !this.dirty) root.dataset.dirtyUrl = window.location.href; // where Back must come back to
      this.dirty = dirty;
      root.toggleAttribute("data-dirty", dirty);
      root.querySelectorAll("[data-dirty-save], [data-dirty-cancel]").forEach((button) => { button.disabled = !dirty; });
    },
    cancel() {
      if (this.forced) { // nothing kept to go back to (a page loaded with errors): load the saved values
        window.dispatchEvent(new CustomEvent(RELEASE, { detail: root }));
        window.location.assign(window.location.href);
        return;
      }
      restore(root, start);
      // What the errors said was about the values just put back (Stripe leaves them showing).
      root.querySelectorAll("[data-dirty-errors]").forEach((note) => { note.hidden = true; });
      root.querySelectorAll("[aria-invalid='true']").forEach((field) => field.removeAttribute("aria-invalid"));
      this.check();
    },
  };
}

/* ------------------------------------------------------------------------------------------------------ the guard */

function changedForms(scope = document) {
  return [...scope.querySelectorAll("[data-dirty-guard][data-dirty]")];
}

export function isDirty(scope = document) {
  return changedForms(scope).length > 0;
}

export function confirmLeave(scope = document, dialogId = "") {
  if (!isDirty(scope)) return Promise.resolve(true);
  const dialog = document.getElementById(dialogId || "ui-leave-guard") || document.getElementById("ui-container-guard");
  if (!dialog || typeof dialog.showModal !== "function" || dialog.open) {
    // A page without the dialog (it forgot ui/components/leave_guard.html): the browser's own question.
    const leave = window.confirm(dialog?.querySelector("#ui-leave-title")?.textContent || "Leave without saving changes?");
    if (leave) window.dispatchEvent(new CustomEvent(RELEASE, { detail: scope === document ? null : scope }));
    return Promise.resolve(leave);
  }
  return new Promise((resolve) => {
    dialog.returnValue = "";
    dialog.addEventListener("close", () => {
      const leave = dialog.returnValue === "leave";
      if (leave) window.dispatchEvent(new CustomEvent(RELEASE, { detail: scope === document ? null : scope }));
      resolve(leave);
    }, { once: true });
    dialog.showModal();
  });
}

/* Goes on once the person chose to leave (the same click, submit or request again, let through). */
function askThen(go) {
  confirmLeave().then((leave) => {
    if (!leave) return;
    proceeding = true;
    try {
      go();
    } finally {
      proceeding = false;
    }
  });
}

function leavesThePage(link, event) {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return false;
  if (link.hasAttribute("download") || link.closest("[data-dirty-skip], dialog")) return false;
  if (link.target && link.target !== "_self") return false;
  if (link.matches(HTMX_VERBS)) return false; // htmx's own request: the htmx:confirm check sees it when it loads a page
  const url = new URL(link.href, window.location.href);
  if (!/^https?:$/.test(url.protocol)) return false;
  const here = window.location;
  return !(url.hash && url.pathname === here.pathname && url.search === here.search); // a jump within the page
}

function loadsAPage(form) {
  if (form.closest("[data-dirty-skip], dialog") || form.method === "dialog") return false;
  return !(form.matches(HTMX_VERBS) || form.closest("[hx-boost='true'], [data-hx-boost='true']"));
}

export function initLeaveGuard() {
  document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-leave-resume], [data-leave-confirm]");
    const dialog = button?.closest("dialog") || (event.target.matches?.("dialog.el-leave") ? event.target : null);
    if (dialog) dialog.close(button?.hasAttribute("data-leave-confirm") ? "leave" : ""); // a click beside it resumes
  });
  document.addEventListener("click", (event) => {
    const link = event.target.closest?.("a[href]");
    if (proceeding || event.defaultPrevented || !link || !isDirty() || !leavesThePage(link, event)) return;
    event.preventDefault();
    event.stopImmediatePropagation(); // before htmx's boost sees it
    askThen(() => link.click());
  }, true);
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (proceeding || event.defaultPrevented) return;
    if (form.closest("[data-dirty-guard]")) {
      if (loadsAPage(form)) submittingItself = true; // its own Save, posting the page: no question on unload
      return;
    }
    if (!isDirty() || !loadsAPage(form)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const submitter = event.submitter;
    askThen(() => form.requestSubmit(submitter && submitter.form === form ? submitter : undefined));
  }, true);
  document.addEventListener("htmx:confirm", (event) => {
    const { target, elt } = event.detail;
    if (proceeding || !isDirty() || !target || elt?.closest?.("[data-dirty-guard], [data-dirty-skip]")) return;
    if (target.id !== "main-content" && target !== document.body) return; // not a page change
    event.preventDefault();
    askThen(() => event.detail.issueRequest(true));
  });
  // Back (or Forward) within the page's history: htmx would load the other page into this one. The address has
  // already changed, so this page's address goes back on top first; leaving goes back to where the person asked.
  window.addEventListener("popstate", (event) => {
    if (proceeding || !event.state?.htmx || !isDirty()) return;
    event.stopImmediatePropagation(); // before htmx's onpopstate
    const here = changedForms()[0].dataset.dirtyUrl || window.location.href;
    window.history.pushState({ htmx: true }, "", here);
    askThen(() => window.history.back());
  }, true);
  window.addEventListener("beforeunload", (event) => {
    if (proceeding || submittingItself || !isDirty()) return;
    event.preventDefault();
    event.returnValue = "";
  });
  window.addEventListener("pageshow", () => { submittingItself = false; });
}
