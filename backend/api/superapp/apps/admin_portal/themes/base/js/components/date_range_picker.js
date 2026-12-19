/* elDateRangePicker (themes/base/templates/components/inputs/date_range_picker.html, components/inputs/date_range_picker.py): the
 * date range control. The chip opens the popover with a draft of the range: a period (dates written by the server),
 * the Start / End fields or the days of the two months change only the draft (a first click sets Start and empties
 * End, moving the pointer previews the range, a second click sets End); Apply writes the two hidden fields, fires
 * "change" on them and "date-range-apply" on the control, names the range on the chip and, with data-submit, submits
 * the form around it. Esc or a click outside drops the draft. Inline (data-inline): no chip, popover or Apply; each
 * change goes straight into the fields. Days after data-max can't be picked. Keyboard: Tab reaches the month's
 * selected day (or today), arrows move by a day or a week, Page Up / Down by a month, Home / End to the week's ends,
 * Enter picks. Dates are UTC midnights throughout, so daylight saving never shifts a day; names of months and days
 * come from the browser in the page's language (Intl). */
const DAY_MS = 86400000;

function parse(text) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text || "");
  if (!match) return null;
  const date = new Date(Date.UTC(+match[1], +match[2] - 1, +match[3]));
  return date.getUTCDate() === +match[3] ? date : null;
}

function iso(date) {
  return date ? date.toISOString().slice(0, 10) : "";
}

function addDays(date, days) {
  return new Date(date.getTime() + days * DAY_MS);
}

function monthStart(date, offset = 0) {
  return new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + offset, 1));
}

function sameDay(a, b) {
  return Boolean(a && b) && a.getTime() === b.getTime();
}

function button(className, label, text) {
  const node = document.createElement("button");
  node.type = "button";
  node.className = className;
  if (label) node.setAttribute("aria-label", label);
  if (text) node.textContent = text;
  return node;
}

export function dateRangePicker() {
  let root = null; // not reactive: Alpine would wrap the element
  let format = null;
  return {
    open: false,
    start: null,
    end: null,
    hover: null,
    view: null,
    focusDay: null,
    init() {
      root = this.$root;
      const lang = root.dataset.lang || document.documentElement.lang || undefined;
      format = {
        month: new Intl.DateTimeFormat(lang, { month: "long", year: "numeric", timeZone: "UTC" }),
        weekday: new Intl.DateTimeFormat(lang, { weekday: "short", timeZone: "UTC" }),
        short: new Intl.DateTimeFormat(lang, { month: "short", timeZone: "UTC" }),
        long: new Intl.DateTimeFormat(lang, { month: "long", timeZone: "UTC" }),
        full: new Intl.DateTimeFormat(lang, { dateStyle: "full", timeZone: "UTC" }),
      };
      this.reset();
      if (this.inline()) this.render();
    },
    inline() {
      return root.hasAttribute("data-inline");
    },
    today() {
      return parse(root.dataset.today) || parse(iso(new Date()));
    },
    max() {
      return parse(root.dataset.max);
    },
    months() {
      return root.dataset.months === "1" || window.matchMedia("(max-width: 639.98px)").matches ? 1 : 2;
    },
    // The draft starts from what the fields hold.
    reset() {
      this.start = parse(this.$refs.startOut.value);
      this.end = parse(this.$refs.endOut.value);
      this.hover = null;
      // The end's month on the right (Stripe: November | December for 5–11 Dec).
      this.view = monthStart(this.end || this.start || this.today(), 1 - this.months());
      this.focusDay = this.end || this.start || this.today();
      this.syncFields();
    },
    toggle() {
      this.open ? this.cancel() : this.show();
    },
    show() {
      this.reset();
      this.open = true;
      this.$nextTick(() => {
        this.render();
        // A phone would open its keyboard for the Start field: the chosen period (or the first) takes the focus.
        const phone = window.matchMedia("(max-width: 639.98px)").matches;
        const period = root.querySelector('.el-drp-period[aria-pressed="true"]') || root.querySelector(".el-drp-period");
        (phone ? period || this.$refs.cal.querySelector('[tabindex="0"]') : this.$refs.startIn)?.focus();
      });
    },
    cancel(refocus = false) {
      if (!this.open) return;
      this.open = false;
      if (refocus) this.$refs.trigger?.focus();
    },
    pickPeriod(item) {
      this.start = parse(item.dataset.start);
      this.end = parse(item.dataset.end);
      this.hover = null;
      if (this.end || this.start) {
        this.view = monthStart(this.end || this.start, 1 - this.months());
        this.focusDay = this.end || this.start;
      }
      this.changed();
    },
    typed() {
      const start = parse(this.$refs.startIn.value);
      const end = parse(this.$refs.endIn.value);
      this.start = start && end && end < start ? end : start;
      this.end = start && end && end < start ? start : end;
      if (this.end || this.start) {
        this.view = monthStart(this.end || this.start, 1 - this.months());
        this.focusDay = this.end || this.start;
      }
      this.changed(false);
    },
    clear() {
      this.start = null;
      this.end = null;
      this.hover = null;
      this.changed();
    },
    apply() {
      const start = this.start;
      const end = this.end || this.start; // one day picked: that day
      this.commit(start, end);
      this.open = false;
      this.$refs.trigger?.focus();
      const form = root.closest("form");
      if (root.hasAttribute("data-submit") && form) form.requestSubmit();
    },
    commit(start, end) {
      const outs = [
        [this.$refs.startOut, iso(start)],
        [this.$refs.endOut, iso(end)],
      ];
      for (const [field, value] of outs) {
        if (field.value === value) continue;
        field.value = value;
        field.dispatchEvent(new Event("input", { bubbles: true }));
        field.dispatchEvent(new Event("change", { bubbles: true }));
      }
      const period = this.period(start, end);
      if (this.$refs.chipValue) this.$refs.chipValue.textContent = period ? period.textContent : this.label(start, end);
      root.dispatchEvent(
        new CustomEvent("date-range-apply", { bubbles: true, detail: { start: iso(start), end: iso(end), preset: period?.dataset.key || "" } }),
      );
    },
    // The range as the server writes it (date_range_picker.range_label): the language's DATE_FORMAT, without the
    // year for a day of this year.
    label(start, end) {
      const thisYear = parse(root.dataset.today)?.getUTCFullYear();
      const pattern = (date) => (date.getUTCFullYear() === thisYear && root.dataset.formatYear) || root.dataset.format || "Y-m-d";
      const day = (date) => djangoDate(date, pattern(date), format);
      if (start && end) return sameDay(start, end) ? day(start) : `${day(start)} → ${day(end)}`;
      return root.dataset.empty || "";
    },
    period(start, end) {
      return [...root.querySelectorAll(".el-drp-period")].find((item) => item.dataset.start === iso(start) && item.dataset.end === iso(end)) || null;
    },
    // The draft changed: the fields, the periods and the months follow; inline, the hidden fields too.
    changed(fields = true) {
      if (fields) this.syncFields();
      this.syncPeriods();
      this.render();
      if (this.inline()) this.commit(this.start, this.end || this.start);
    },
    syncFields() {
      if (this.$refs.startIn) this.$refs.startIn.value = iso(this.start);
      if (this.$refs.endIn) this.$refs.endIn.value = iso(this.end);
      this.syncPeriods();
    },
    syncPeriods() {
      const on = this.period(this.start, this.end);
      root.querySelectorAll(".el-drp-period").forEach((item) => item.setAttribute("aria-pressed", String(item === on)));
    },
    disabled(day) {
      const max = this.max();
      return Boolean(max && day > max);
    },
    clickDay(event) {
      const cell = event.target.closest("[data-day]");
      if (cell) {
        this.pickDay(parse(cell.dataset.day));
        return;
      }
      const step = event.target.closest("[data-step]");
      if (step && !step.disabled) {
        this.view = monthStart(this.view, +step.dataset.step);
        this.render();
      }
    },
    pickDay(day) {
      if (!day || this.disabled(day)) return;
      if (!this.start || this.end) {
        this.start = day;
        this.end = null;
      } else if (day < this.start) {
        this.end = this.start;
        this.start = day;
      } else {
        this.end = day;
      }
      this.hover = null;
      this.focusDay = day;
      this.changed();
      this.$nextTick(() => this.$refs.cal.querySelector(`[data-day="${iso(day)}"]`)?.focus());
    },
    hoverDay(event) {
      if (!this.start || this.end) return;
      const cell = event.type === "mouseleave" ? null : event.target.closest("[data-day]");
      const day = cell ? parse(cell.dataset.day) : null;
      if (sameDay(day, this.hover)) return;
      this.hover = day;
      this.paint();
    },
    keyDay(event) {
      const cell = event.target.closest("[data-day]");
      if (!cell) return;
      const day = parse(cell.dataset.day);
      const weekday = (day.getUTCDay() - this.weekStart() + 7) % 7;
      const moves = {
        ArrowLeft: -1,
        ArrowRight: 1,
        ArrowUp: -7,
        ArrowDown: 7,
        Home: -weekday,
        End: 6 - weekday,
      };
      let next = null;
      if (event.key in moves) next = addDays(day, moves[event.key]);
      else if (event.key === "PageUp") next = shiftMonth(day, -1);
      else if (event.key === "PageDown") next = shiftMonth(day, 1);
      if (!next) return;
      event.preventDefault();
      this.focusDay = next;
      const first = this.view;
      const last = monthStart(this.view, this.months());
      if (next < first) this.view = monthStart(next);
      else if (next >= last) this.view = monthStart(next, 1 - this.months());
      if (this.start && !this.end) this.hover = next;
      this.render();
      this.$refs.cal.querySelector(`[data-day="${iso(next)}"]`)?.focus();
    },
    weekStart() {
      return Number(root.dataset.weekStart || 0) % 7;
    },
    // The two months (or one): built with DOM calls only (no HTML strings), then painted.
    render() {
      const cal = this.$refs.cal;
      if (!cal || !this.view) return;
      const count = this.months();
      const max = this.max();
      const lastShown = monthStart(this.view, count);
      const days = [];
      cal.replaceChildren();
      for (let index = 0; index < count; index += 1) {
        const first = monthStart(this.view, index);
        const month = document.createElement("div");
        month.className = "el-drp-month";
        const head = document.createElement("div");
        head.className = "el-drp-month-head";
        if (index === 0) {
          const prev = button("el-drp-step", root.dataset.prev);
          prev.dataset.step = "-1";
          prev.appendChild(chevron(true));
          head.appendChild(prev);
        }
        const title = document.createElement("span");
        title.className = "el-drp-month-title";
        title.textContent = format.month.format(first);
        title.setAttribute("aria-live", "polite");
        head.appendChild(title);
        if (index === count - 1) {
          const next = button("el-drp-step", root.dataset.next);
          next.dataset.step = "1";
          next.disabled = Boolean(max && lastShown > max);
          next.appendChild(chevron(false));
          head.appendChild(next);
        }
        month.appendChild(head);
        const grid = document.createElement("div");
        grid.className = "el-drp-grid";
        grid.setAttribute("role", "grid");
        grid.setAttribute("aria-label", format.month.format(first));
        const week = document.createElement("div");
        week.className = "el-drp-week";
        week.setAttribute("role", "row");
        for (let d = 0; d < 7; d += 1) {
          const name = document.createElement("span");
          name.setAttribute("role", "columnheader");
          // 4 Jan 1970 was a Sunday.
          name.textContent = format.weekday.format(new Date(Date.UTC(1970, 0, 4 + ((d + this.weekStart()) % 7))));
          week.appendChild(name);
        }
        grid.appendChild(week);
        const lead = (first.getUTCDay() - this.weekStart() + 7) % 7;
        let row = null;
        const total = Math.round((monthStart(first, 1) - first) / DAY_MS);
        for (let slot = 0; slot < lead + total; slot += 1) {
          if (slot % 7 === 0) {
            row = document.createElement("div");
            row.className = "el-drp-row";
            row.setAttribute("role", "row");
            grid.appendChild(row);
          }
          const holder = document.createElement("span");
          holder.setAttribute("role", "gridcell");
          if (slot >= lead) {
            const day = addDays(first, slot - lead);
            const cell = button("el-drp-day", format.full.format(day), String(day.getUTCDate()));
            cell.dataset.day = iso(day);
            cell.tabIndex = -1;
            cell.disabled = Boolean(max && day > max);
            holder.appendChild(cell);
            days.push(cell);
          }
          row.appendChild(holder);
        }
        month.appendChild(grid);
        cal.appendChild(month);
      }
      const focus = days.find((cell) => cell.dataset.day === iso(this.focusDay) && !cell.disabled)
        || days.find((cell) => cell.dataset.day === iso(this.end || this.start)) || days.find((cell) => !cell.disabled);
      if (focus) focus.tabIndex = 0;
      this.paint();
    },
    // The range's look on the days already drawn: ends, the band between them (or up to the hovered day), today.
    paint() {
      const cal = this.$refs.cal;
      if (!cal) return;
      const start = this.start;
      let end = this.end || (start && this.hover) || null;
      let from = start;
      if (from && end && end < from) [from, end] = [end, from];
      const today = iso(this.today());
      cal.querySelectorAll("[data-day]").forEach((cell) => {
        const day = cell.dataset.day;
        const isStart = Boolean(from) && day === iso(from);
        const isEnd = Boolean(end) && day === iso(end);
        cell.classList.toggle("is-start", isStart);
        cell.classList.toggle("is-end", isEnd || (isStart && !end));
        cell.classList.toggle("in-range", Boolean(from && end) && day > iso(from) && day < iso(end));
        cell.classList.toggle("is-preview", !this.end && Boolean(this.hover));
        cell.classList.toggle("is-today", day === today);
        cell.setAttribute("aria-pressed", String(isStart || isEnd));
        cell.parentElement.classList.toggle("in-band", Boolean(from && end) && day >= iso(from) && day <= iso(end) && iso(from) !== iso(end));
        cell.parentElement.classList.toggle("band-start", Boolean(from && end) && isStart && iso(from) !== iso(end));
        cell.parentElement.classList.toggle("band-end", Boolean(from && end) && isEnd && iso(from) !== iso(end));
      });
    },
  };
}

// A date in a Django date format (the few parts a DATE_FORMAT uses; a backslash keeps the next letter as it is).
function djangoDate(date, pattern, format) {
  const pad = (n) => String(n).padStart(2, "0");
  const parts = {
    d: () => pad(date.getUTCDate()),
    j: () => String(date.getUTCDate()),
    m: () => pad(date.getUTCMonth() + 1),
    n: () => String(date.getUTCMonth() + 1),
    M: () => format.short.format(date).replace(/\.$/, ""),
    b: () => format.short.format(date).replace(/\.$/, "").toLowerCase(),
    N: () => format.short.format(date),
    F: () => format.long.format(date),
    Y: () => String(date.getUTCFullYear()),
    y: () => String(date.getUTCFullYear()).slice(-2),
  };
  let text = "";
  for (let i = 0; i < pattern.length; i += 1) {
    const char = pattern[i];
    if (char === "\\") text += pattern[++i] ?? "";
    else text += parts[char] ? parts[char]() : char;
  }
  return text;
}

function shiftMonth(day, months) {
  const target = monthStart(day, months);
  const last = addDays(monthStart(target, 1), -1).getUTCDate();
  return new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth(), Math.min(day.getUTCDate(), last)));
}

function chevron(left) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", "16");
  svg.setAttribute("height", "16");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.875"); // 16 px (ui/icons.py stroke_for)
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", left ? "m15 18-6-6 6-6" : "m9 18 6-6-6-6"); // Lucide's chevrons
  svg.appendChild(path);
  return svg;
}
