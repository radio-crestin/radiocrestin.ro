// The partner portal's Alpine components (Alpine's CSP build: logic lives here, templates only name it).
document.addEventListener("alpine:init", () => {
  // The ownership form: a person is its own representative, so the representative's fields hide for one.
  window.Alpine.data("ownerForm", (initial) => ({
    ownerType: initial || "",
    get isEntity() {
      return this.ownerType !== "individual";
    },
    pick(event) {
      this.ownerType = event.target.value;
    },
    // The chosen type's card is drawn selected (the theme's .el-radio-card.on).
    cardClass(value) {
      return this.ownerType === value ? "on" : "";
    },
  }));

  // A filter form (Statistici's station, the songs' order): choosing sends it; its button is only for pages without
  // scripts.
  window.Alpine.data("autoSubmit", () => ({
    manual: false,
    submit(event) {
      event.target.form.requestSubmit();
    },
  }));
});

// Unfold's app.js (the theme component needs it) writes a chosen file's name into the first text field three levels
// above any file input, a helper for its own file widget: here that is the station's name. Its marker tells it the
// input is taken care of. Runs before DOMContentLoaded (a deferred script), when app.js looks for file inputs.
for (const input of document.querySelectorAll("input[type=file]")) {
  input.hasChangeListener = true;
}
