/* Import and export dialogs (ui/admin/import_body.html, export_body.html).
 * elImportFile: the chosen (or dropped) file's name and size, and its format
 * picked from the file's name. elExportFields (export_body.html): the date
 * range's Custom shows the date range control; "Default (N)" / "All columns"
 * tick the boxes, "Custom" shows them by group, each with "Select all";
 * Export waits for a column (and Custom's dates); the dialog closes once the
 * download starts.
 * Admins on Unfold's own list keep django-import-export's pages: their links
 * stay plain links (ui/policy.py wants_exchange). */
import { closeModal } from "./common.js";

export function importFile() {
  return {
    fileText: "",
    picked(event) {
      const file = event.target.files && event.target.files[0];
      if (!file) {
        this.fileText = "";
        return;
      }
      this.fileText = `${file.name} · ${Math.max(1, Math.round(file.size / 1024))} KB`;
      const ext = (file.name.split(".").pop() || "").toLowerCase();
      const want = ext === "yml" ? "yaml" : ext;
      const select = this.$root.querySelector("select[name=format]");
      if (!select || !want) return;
      const option = [...select.options].find(
        (o) => o.text.toLowerCase().includes(want) || (want.startsWith("xls") && /excel/i.test(o.text)),
      );
      if (option && select.value !== option.value) {
        select.value = option.value;
        select.dispatchEvent(new Event("change", { bubbles: true }));
      }
    },
    dropped(event) {
      const input = this.$root.querySelector("input[type=file]");
      if (!input || !event.dataTransfer?.files?.length) return;
      input.files = event.dataTransfer.files;
      this.picked({ target: input });
    },
  };
}

export function exportFields() {
  return {
    ready: true,
    custom: false,
    columns: "default",
    init() {
      this.custom = Boolean(this.$root.querySelector('input[name="ui_range"][value="custom"]:checked'));
      this.$root.addEventListener("change", () => this.refresh());
      this.$root.addEventListener("date-range-apply", () => this.refresh());
      this.$nextTick(() => this.refresh());
    },
    boxes(scope = this.$root) {
      return [...scope.querySelectorAll(".el-xp-colboxes input[type=checkbox]")];
    },
    isCustom() {
      return this.columns === "custom";
    },
    isColumns(name) {
      return this.columns === name;
    },
    // "Default (N)" ticks the list's visible columns again (the boxes' first state), "All columns" every one.
    preset() {
      this.columns = this.$refs.preset.value;
      if (this.columns === "all") this.boxes().forEach((box) => { box.checked = true; });
      if (this.columns === "default") this.boxes().forEach((box) => { box.checked = box.defaultChecked; });
      this.refresh();
    },
    pickRange(event) {
      this.custom = event.target.value === "custom";
      this.refresh();
    },
    group(event) {
      const group = event.target.closest("[data-group]");
      this.boxes(group).forEach((box) => { box.checked = event.target.checked; });
      this.refresh();
    },
    refresh() {
      this.$root.querySelectorAll("[data-group]").forEach((group) => {
        const boxes = this.boxes(group);
        const ticked = boxes.filter((box) => box.checked).length;
        const head = group.querySelector("[data-group-all]");
        head.checked = ticked === boxes.length;
        head.indeterminate = ticked > 0 && ticked < boxes.length;
      });
      const anyColumn = this.boxes().some((box) => box.checked);
      const start = this.$root.querySelector('input[type=hidden][name="ui_range_start"]')?.value;
      const end = this.$root.querySelector('input[type=hidden][name="ui_range_end"]')?.value;
      this.ready = anyColumn && (!this.custom || Boolean(start || end));
    },
    // The download starts: the dialog closes (the page version stays).
    done() {
      const cancel = this.$root.closest("[data-ui-frame]")?.querySelector("[data-ui-cancel]");
      if (cancel) setTimeout(() => cancel.click(), 300);
      else if (this.$root.closest("#modal-content")) setTimeout(closeModal, 300);
    },
  };
}
