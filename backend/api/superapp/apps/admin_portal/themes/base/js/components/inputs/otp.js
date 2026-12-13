/* elOtp (themes/base/templates/components/inputs/otp.html): one box per character over the code field the form posts. A
 * character moves on, Backspace goes back (and clears), arrows move, a pasted or autofilled code fills every box.
 * Letters are refused when the code is numeric. */
export function otp() {
  return {
    init() {
      const raw = this.raw();
      const first = this.boxes()[0];
      if (raw.id && first) {
        first.id = raw.id;
        raw.removeAttribute("id");
      }
      const group = this.$root.querySelector(".el-otp-boxes");
      for (const name of ["aria-describedby", "aria-invalid"]) {
        if (raw.hasAttribute(name)) group.setAttribute(name, raw.getAttribute(name));
      }
      raw.setAttribute("tabindex", "-1");
      raw.setAttribute("aria-hidden", "true");
      this.$root.classList.add("is-ready");
    },
    raw() {
      return this.$root.querySelector(".el-otp-raw");
    },
    boxes() {
      return [...this.$root.querySelectorAll(".el-otp-box")];
    },
    allowed(text) {
      const chars = [...String(text).replace(/\s/g, "")];
      return this.$root.dataset.numeric ? chars.filter((c) => /[0-9]/.test(c)) : chars;
    },
    write() {
      const raw = this.raw();
      raw.value = this.boxes().map((box) => box.value).join("");
      raw.dispatchEvent(new Event("input", { bubbles: true }));
      raw.dispatchEvent(new Event("change", { bubbles: true }));
    },
    fill(from, text) {
      const boxes = this.boxes();
      const chars = this.allowed(text);
      chars.forEach((char, offset) => {
        if (boxes[from + offset]) boxes[from + offset].value = char;
      });
      this.write();
      boxes[Math.min(from + chars.length, boxes.length - 1)]?.focus();
    },
    typed(event) {
      const box = event.target;
      const index = Number(box.dataset.index);
      const text = box.value;
      box.value = "";
      if (text.length > 1) {
        this.fill(index, text); // autofill or a fast typist
        return;
      }
      const [char] = this.allowed(text);
      box.value = char || "";
      this.write();
      if (char) this.boxes()[index + 1]?.focus();
    },
    paste(event) {
      this.fill(Number(event.target.dataset.index), event.clipboardData?.getData("text") || "");
    },
    keys(event) {
      const boxes = this.boxes();
      const index = Number(event.target.dataset.index);
      if (event.key === "Backspace" && !event.target.value && index > 0) {
        event.preventDefault();
        boxes[index - 1].value = "";
        boxes[index - 1].focus();
        this.write();
      } else if (event.key === "ArrowLeft" && index > 0) {
        event.preventDefault();
        boxes[index - 1].focus();
      } else if (event.key === "ArrowRight" && index < boxes.length - 1) {
        event.preventDefault();
        boxes[index + 1].focus();
      }
    },
    focused(event) {
      event.target.select();
    },
  };
}
