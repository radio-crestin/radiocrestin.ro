/* elTags (themes/base/templates/components/inputs/tags.html): chips over a text field of comma-separated tags. Enter, Tab (with
 * text) or a comma adds the typed tag, Backspace in the empty entry removes the last, × removes one. The hidden text
 * field always holds the tags joined with ", ": that is what the form posts. */
function splitTags(text) {
  return [...new Set(String(text || "").split(",").map((t) => t.trim()).filter(Boolean))];
}

export function tags() {
  return {
    tags: [],
    texts: {},
    init() {
      const raw = this.raw();
      try {
        this.texts = JSON.parse(this.$root.dataset.texts || "{}");
      } catch {
        this.texts = {};
      }
      this.tags = splitTags(raw.value);
      // The entry takes the field's id and description, so the form's label and help name it; the field hides.
      const entry = this.$refs.entry;
      if (raw.id) {
        entry.id = raw.id;
        raw.removeAttribute("id");
      }
      for (const name of ["aria-describedby", "aria-invalid", "placeholder", "disabled"]) {
        if (raw.hasAttribute(name)) entry.setAttribute(name, raw.getAttribute(name));
      }
      raw.setAttribute("tabindex", "-1");
      raw.setAttribute("aria-hidden", "true");
      this.$root.classList.add("is-ready");
    },
    raw() {
      return this.$root.querySelector(".el-tags-raw");
    },
    write() {
      const raw = this.raw();
      raw.value = this.tags.join(", ");
      raw.dispatchEvent(new Event("input", { bubbles: true }));
      raw.dispatchEvent(new Event("change", { bubbles: true }));
    },
    add(text) {
      const fresh = splitTags(text).filter((t) => !this.tags.includes(t));
      if (!fresh.length) return;
      this.tags = [...this.tags, ...fresh];
      this.write();
    },
    remove(tag) {
      this.tags = this.tags.filter((t) => t !== tag);
      this.write();
      this.focusEntry();
    },
    removeLabel(tag) {
      return (this.texts.remove || "%(tag)s").replace("%(tag)s", tag);
    },
    focusEntry() {
      this.$refs.entry.focus();
    },
    commit() {
      const entry = this.$refs.entry;
      if (!entry.value.trim()) return;
      this.add(entry.value);
      entry.value = "";
    },
    typed() {
      // A comma typed or pasted ends a tag; a suggestion picked from the list is a whole one.
      if (this.$refs.entry.value.includes(",")) this.commit();
    },
    key(event) {
      const entry = this.$refs.entry;
      if (event.key === "Enter" || (event.key === "Tab" && entry.value.trim())) {
        if (!entry.value.trim()) return;
        event.preventDefault();
        this.commit();
      } else if (event.key === "Backspace" && !entry.value && this.tags.length) {
        this.tags = this.tags.slice(0, -1);
        this.write();
      }
    },
  };
}
