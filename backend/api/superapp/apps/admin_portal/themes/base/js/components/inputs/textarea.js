/* elAutoTextarea (themes/base/templates/components/inputs/textarea.html): the character count against the maximum ("120 /
 * 500", .is-near in the last tenth), and growing with the text where the browser lacks field-sizing: content. */
const GROWS = typeof CSS !== "undefined" && CSS.supports?.("field-sizing", "content");

export function autoTextarea() {
  return {
    init() {
      this.update();
    },
    update() {
      const area = this.$root.querySelector("textarea");
      if (!area) return;
      if (!GROWS) {
        area.style.height = "auto";
        area.style.height = `${area.scrollHeight + 2}px`;
      }
      const count = this.$refs.count;
      if (!count) return;
      const limit = Number(count.dataset.limit);
      const used = area.value.replace(/\r\n/g, "\n").length;
      count.textContent = `${used} / ${limit}`;
      count.classList.toggle("is-near", used >= limit * 0.9);
    },
  };
}
