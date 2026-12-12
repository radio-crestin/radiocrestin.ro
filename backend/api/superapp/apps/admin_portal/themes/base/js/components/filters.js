/* The Filter popover of the theme's list (themes/base/templates/ui/list/filter.html, filter_field.html; ui/filters/).
 * - elFilterPop: the button and the popover; its list of filters (searchable when long) drills into one filter's view
 *   (`field`), ‹ goes back, Esc closes from any level, focus returns to the button. A pill's name above the table
 *   ([data-open-filter]) opens the popover at its filter.
 * - elFilterField: one filter's view. Its operator, value and boxes become plain lookups on Apply (`lookups()`); Apply
 *   waits for a value (`ready`). The new address is the list's own with this filter's parameters (and the page)
 *   replaced; htmx fetches the results into the page (the Filter button, the tabs and the pills follow out of band)
 *   and the server puts the address in the history (X-UI-Push -> HX-Push-Url).
 * - Related records are searched with the related admin's autocomplete (Django's view: its search fields, queryset and
 *   view permission); the results become boxes, built with DOM calls (no HTML strings). */
const DAY_MS = 86400000;

function parseDay(text) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text || "");
  return match ? new Date(Date.UTC(+match[1], +match[2] - 1, +match[3])) : null;
}

function isoDay(date) {
  return date.toISOString().slice(0, 10);
}

function monthsBefore(day, months) {
  const target = new Date(Date.UTC(day.getUTCFullYear(), day.getUTCMonth() - months, 1));
  const last = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
  return new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth(), Math.min(day.getUTCDate(), last)));
}

function readJson(text, fallback) {
  try {
    return JSON.parse(text || "");
  } catch {
    return fallback;
  }
}

// Fetch the list's results for `url` and push the address (ui/admin.py answers HX-Push-Url to X-UI-Push).
export function goToList(url) {
  if (!window.htmx) {
    window.location.href = url;
    return;
  }
  window.htmx.ajax("GET", url, { target: "#ui-results", swap: "outerHTML", headers: { "X-UI-Push": "1" } });
}

export function filterPop() {
  return {
    open: false,
    built: false, // its fields are made when it first opens (filter.html <template x-if>): a lighter page
    field: "",
    nothing: false,
    init() {
      window.addEventListener("ui-container-open", () => this.close());
      this.$root.ownerDocument.addEventListener("click", (event) => {
        const pill = event.target instanceof Element ? event.target.closest("[data-open-filter]") : null;
        if (!pill || !this.$root.isConnected) return;
        event.preventDefault();
        this.show(pill.dataset.openFilter);
      });
    },
    toggle() {
      this.open ? this.close() : this.show("");
    },
    show(field) {
      if (!this.built) {
        this.built = true;
        this.$nextTick(() => window.htmx?.process(this.$refs.pop)); // its pills' links (hx-get)
      }
      this.field = field || "";
      this.open = true;
      this.$nextTick(() => this.focusInside());
    },
    close(refocus = false) {
      if (!this.open) return;
      this.open = false;
      this.field = "";
      if (refocus) this.$refs.trigger.focus();
    },
    isField(key) {
      return this.field === key;
    },
    openField(key) {
      this.field = key;
      this.$nextTick(() => this.focusInside());
    },
    back() {
      const was = this.field;
      this.field = "";
      this.$nextTick(() => this.$refs.pop.querySelector(`[data-key-row="${was}"]`)?.focus() || this.focusInside());
    },
    focusInside() {
      const scope = this.field ? this.$refs.pop.querySelector(`form[data-key="${this.field}"]`) : this.$refs.pop.querySelector(".el-filter-list");
      const target = scope?.querySelector("[data-autofocus]:not([hidden])") || [...(scope?.querySelectorAll("input:not([type=hidden]), select, button") || [])].find((el) => el.offsetParent && !el.classList.contains("el-filter-back"));
      target?.focus();
    },
    search(event) {
      const wanted = event.target.value.trim().toLowerCase();
      let shown = 0;
      this.$refs.pop.querySelectorAll(".el-filter-row").forEach((row) => {
        const hit = !wanted || row.dataset.title.includes(wanted);
        row.hidden = !hit;
        if (hit) shown += 1;
      });
      this.nothing = shown === 0;
    },
    go(url) {
      this.close(true);
      goToList(url);
    },
  };
}

export function filterField() {
  let root = null;
  return {
    op: "",
    ready: false,
    loaded: false,
    init() {
      root = this.$root;
      this.op = this.$refs.op?.value || "";
      this.$nextTick(() => this.refresh());
      // Related records: the first ones arrive when the view opens (not with the page).
      this.$watch("field", (key) => {
        if (key !== root.dataset.key || !root.dataset.search || this.loaded) return;
        this.loaded = true;
        this.find();
      });
    },
    kind() {
      return root.dataset.kind;
    },
    names() {
      return readJson(root.dataset.names, {});
    },
    setOp(event) {
      this.op = event.target.value;
      this.$nextTick(() => {
        this.refresh();
        const next = this.op === "last" ? this.$refs.n : this.showsDay() ? this.$refs.day : this.$refs.a || this.$refs.text;
        next?.focus();
      });
    },
    isOp(op) {
      return this.op === op;
    },
    showsDay() {
      return ["equal", "after", "before"].includes(this.op);
    },
    refresh() {
      this.ready = this.lookups().some(([, value]) => value !== "");
    },
    ticked() {
      return [...root.querySelectorAll('input[name="v"]:checked')].map((box) => box.value);
    },
    // The filter's lookups, [name, value] pairs (ui/filters/fields.py names them).
    lookups() {
      const names = this.names();
      const kind = this.kind();
      if (kind === "date") return this.dateLookups(names);
      if (kind === "number") {
        const a = (this.$refs.a?.value || "").trim();
        const b = (this.$refs.b?.value || "").trim();
        if (this.op === "between") return [[names.gte, a], [names.lte, b]];
        return [[{ equal: names.exact, greater: names.gt, less: names.lt }[this.op] || names.exact, a]];
      }
      if (kind === "text") {
        const text = (this.$refs.text?.value || "").trim();
        return [[this.op === "equal" ? names.iexact : names.icontains, text]];
      }
      if (kind === "choice" || kind === "related") {
        const ticked = this.ticked();
        const values = ticked.filter((value) => value !== "__empty__");
        const empty = ticked.includes("__empty__");
        return [[names.in, values.join(",")], [names.isnull, empty ? "1" : ""]];
      }
      if (kind === "boolean") {
        const [value] = this.ticked();
        if (value === "__empty__") return [[names.isnull, "1"]];
        return [[names.exact, value || ""]];
      }
      if (kind === "links") {
        const [href] = this.ticked();
        return [["__href__", href || ""]];
      }
      // A filter that draws its own inputs: what they hold, under their own names.
      return [...new FormData(root).entries()].filter(([name]) => name !== "v").map(([name, value]) => [name, String(value).trim()]);
    },
    dateLookups(names) {
      const today = parseDay(root.dataset.today) || parseDay(isoDay(new Date()));
      if (this.op === "last") {
        const count = parseInt(this.$refs.n?.value || "", 10);
        if (!(count > 0)) return [[names.gte, ""]];
        const unit = this.$refs.unit?.value || "days";
        const from = unit === "months" ? new Date(monthsBefore(today, count).getTime() + DAY_MS) : new Date(today.getTime() - ((unit === "weeks" ? count * 7 : count) - 1) * DAY_MS);
        return [[names.gte, isoDay(from)]];
      }
      if (this.op === "between") {
        const start = root.querySelector(".el-drp input[type=hidden][name$='_start']")?.value || "";
        const end = root.querySelector(".el-drp input[type=hidden][name$='_end']")?.value || "";
        return [[names.gte, start], [names.lte, end || start]];
      }
      const day = this.$refs.day?.value || "";
      if (this.op === "after") return [[names.gte, day]];
      if (this.op === "before") return [[names.lte, day]];
      return [[names.gte, day], [names.lte, day]];
    },
    apply() {
      this.refresh();
      if (!this.ready) return;
      const lookups = this.lookups();
      const path = this.$root.closest("[data-path]")?.dataset.path || window.location.pathname;
      const link = lookups.find(([name]) => name === "__href__");
      if (link) {
        this.go(path + link[1]);
        return;
      }
      const params = new URLSearchParams(window.location.search);
      for (const name of [...readJson(root.dataset.expected, []), "p", "look", "e"]) params.delete(name);
      for (const [name, value] of lookups) if (name && value !== "") params.set(name, value);
      const query = params.toString();
      this.go(path + (query ? `?${query}` : ""));
    },
    // Related records: the autocomplete's results as boxes, the ticked ones kept on top.
    find() {
      const url = root.dataset.search;
      const input = this.$refs.q;
      if (!url || !input) return;
      const note = this.$refs.note;
      const term = input.value.trim();
      if (note) note.textContent = input.dataset.loading || "";
      fetch(`${url}&term=${encodeURIComponent(term)}`, { headers: { Accept: "application/json" }, credentials: "same-origin" })
        .then((response) => (response.ok ? response.json() : { results: [] }))
        .then((data) => this.showFound(Array.isArray(data.results) ? data.results : []))
        .catch(() => this.showFound([]));
    },
    showFound(results) {
      const boxes = this.$refs.boxes;
      const kept = new Set(this.ticked());
      boxes.querySelectorAll("label.el-filter-box").forEach((label) => {
        const box = label.querySelector("input");
        if (!box.checked && box.value !== "__empty__") label.remove();
      });
      const empty = boxes.querySelector('input[value="__empty__"]')?.closest("label") || null;
      for (const result of results.slice(0, 50)) {
        const value = String(result.id);
        if (kept.has(value)) continue;
        const label = document.createElement("label");
        label.className = "el-filter-box";
        const box = document.createElement("input");
        box.type = "checkbox";
        box.className = "el-check";
        box.name = "v";
        box.value = value;
        const text = document.createElement("span");
        text.textContent = String(result.text ?? value);
        label.append(box, text);
        boxes.insertBefore(label, empty);
      }
      if (this.$refs.note) this.$refs.note.textContent = results.length ? "" : this.$refs.q?.dataset.nothing || "";
      this.refresh();
    },
  };
}
