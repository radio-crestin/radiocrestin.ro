/* The form inputs' Alpine components (components/inputs/, themes/base/templates/components/inputs/), registered by index.js, and
 * one page-wide rule: a click on an input box's affix or icon puts the caret in its field. */
import { color } from "./color.js";
import { dateRange } from "./date_range.js";
import { fileDrop } from "./file_drop.js";
import { otp } from "./otp.js";
import { searchInput } from "./search.js";
import { tags } from "./tags.js";
import { autoTextarea } from "./textarea.js";

export function registerInputs(Alpine) {
  Alpine.data("elSearchInput", searchInput);
  Alpine.data("elDateRange", dateRange);
  Alpine.data("elTags", tags);
  Alpine.data("elColor", color);
  Alpine.data("elOtp", otp);
  Alpine.data("elFileDrop", fileDrop);
  Alpine.data("elAutoTextarea", autoTextarea);
}

export function initInputs() {
  document.addEventListener("mousedown", (event) => {
    const part = event.target.closest?.(".el-control-affix, .el-control-ic");
    const field = part?.closest(".el-control")?.querySelector("input:not([type=hidden]):not([hidden]), select");
    if (!field) return;
    event.preventDefault();
    field.focus();
  });
}
