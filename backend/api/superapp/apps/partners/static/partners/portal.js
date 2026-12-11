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
