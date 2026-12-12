/* elFileDrop (themes/base/templates/components/inputs/file_drop.html): the zone lights while files are dragged over it (the
 * native input under the pointer takes the drop), the chosen files are listed with their sizes, and while an htmx
 * form sends them a bar shows how far the upload is. */
function size(bytes) {
  const lang = document.documentElement.lang || undefined;
  const [unit, value] = bytes >= 1e6 ? ["megabyte", bytes / 1e6] : bytes >= 1e3 ? ["kilobyte", bytes / 1e3] : ["byte", bytes];
  return new Intl.NumberFormat(lang, { style: "unit", unit, unitDisplay: "short", maximumFractionDigits: 1 }).format(value);
}

export function fileDrop() {
  return {
    init() {
      const form = this.$root.closest("form");
      if (!form) return;
      const progress = (event) => this.progress(event);
      form.addEventListener("htmx:xhr:progress", progress);
      form.addEventListener("htmx:afterRequest", () => this.progress(null));
    },
    over(on) {
      this.$root.classList.toggle("is-over", on);
    },
    chosen(event) {
      const list = this.$refs.files;
      const items = [...(event.target.files || [])].map((file) => {
        const item = document.createElement("li");
        const name = document.createElement("span");
        name.className = "el-drop-name";
        name.textContent = file.name;
        const bytes = document.createElement("span");
        bytes.className = "el-drop-size";
        bytes.textContent = size(file.size);
        item.append(name, bytes);
        return item;
      });
      list.replaceChildren(...items);
      this.over(false);
    },
    progress(event) {
      const box = this.$refs.progress;
      if (!box || !this.$refs.files.children.length) return;
      if (!event || !event.detail?.lengthComputable) {
        box.hidden = true;
        return;
      }
      const share = Math.round((event.detail.loaded / event.detail.total) * 100);
      box.hidden = false;
      this.$refs.bar.style.width = `${share}%`;
      this.$refs.progressText.textContent = `${share}%`;
    },
  };
}
