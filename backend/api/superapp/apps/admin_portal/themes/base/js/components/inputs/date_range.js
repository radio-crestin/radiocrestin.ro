/* elDateRange (themes/base/templates/components/inputs/date_range.html): the menu of periods (the theme's menu, js/components/
 * menu.js) beside two date fields. A picked period's dates (written by the server on the item) go into the fields,
 * which then fire "input" and "change" like typed ones; the period the dates match is ticked and named on the
 * button. */
import { menu } from "../menu.js";

export function dateRange() {
  return {
    ...menu(),
    init() {
      this.sync();
    },
    fields() {
      return this.$root.querySelectorAll(".el-daterange-dates input");
    },
    pick(item) {
      const [start, end] = this.fields();
      for (const [field, value] of [[start, item.dataset.start], [end, item.dataset.end]]) {
        field.value = value;
        field.dispatchEvent(new Event("input", { bubbles: true }));
        field.dispatchEvent(new Event("change", { bubbles: true }));
      }
      this.sync();
      this.close(true);
    },
    sync() {
      const [start, end] = this.fields();
      let matched = null;
      this.$root.querySelectorAll("[data-key]").forEach((item) => {
        const on = !matched && item.dataset.start === start.value && item.dataset.end === end.value;
        if (on) matched = item;
        item.setAttribute("aria-checked", on ? "true" : "false");
      });
      const label = this.$refs.label;
      if (label) label.textContent = matched ? matched.querySelector(".el-opt-main").textContent : label.dataset.default;
    },
  };
}
