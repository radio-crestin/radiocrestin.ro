/* Import and export dialogs (ui/admin/import_body.html, export_body.html).
 * elImportFile: the chosen (or dropped) file's name and size, and its format
 * picked from the file's name. elExportFields: "Select all" ticks or clears
 * every field and follows them; the dialog closes once the download starts.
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
    init() {
      const sync = () => {
        this.$refs.all.checked = this.boxes().every((box) => box.checked);
      };
      this.$root.addEventListener("change", (event) => {
        if (event.target !== this.$refs.all) sync();
      });
      sync(); // the list's visible columns start ticked, not every field
    },
    boxes() {
      return [...this.$root.querySelectorAll(".el-ie-fields input[type=checkbox]")].filter(
        (box) => box !== this.$refs.all,
      );
    },
    all(on) {
      this.boxes().forEach((box) => {
        box.checked = on;
      });
    },
    done() {
      setTimeout(closeModal, 300);
    },
  };
}
