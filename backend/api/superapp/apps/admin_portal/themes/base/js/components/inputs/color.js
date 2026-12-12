/* elColor (themes/base/templates/components/inputs/color.html): swatches coloured from their data-color (set through CSSOM: no
 * inline style), the native picker and the hex field kept in step. The hex field is what the form posts. */
const HEX = /^#[0-9a-f]{6}$/i;

export function color() {
  return {
    init() {
      this.$root.querySelectorAll("[data-color]").forEach((swatch) => swatch.style.setProperty("--c", swatch.dataset.color));
      this.show(this.field().value);
    },
    field() {
      return this.$root.querySelector(".el-control-input");
    },
    set(value) {
      const field = this.field();
      field.value = value.toUpperCase();
      field.dispatchEvent(new Event("input", { bubbles: true }));
      field.dispatchEvent(new Event("change", { bubbles: true }));
    },
    show(value) {
      const valid = HEX.test(value);
      if (valid && this.$refs.native) this.$refs.native.value = value.toLowerCase();
      this.$root.querySelectorAll("[data-color]").forEach((swatch) => {
        swatch.setAttribute("aria-pressed", valid && swatch.dataset.color.toUpperCase() === value.toUpperCase() ? "true" : "false");
      });
    },
    pick(swatch) {
      this.set(swatch.dataset.color);
    },
    native(event) {
      this.set(event.target.value);
    },
    typed(event) {
      if (event.target === this.field()) this.show(event.target.value.trim());
    },
  };
}
