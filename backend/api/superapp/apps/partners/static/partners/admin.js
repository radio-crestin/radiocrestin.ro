// The partner pages' Alpine components in the admin (Alpine's CSP build: logic lives here, templates only name it).
// A plain script in the page's head ({{ form.media }}): it runs before Alpine starts, so it registers on "alpine:init".
document.addEventListener("alpine:init", () => {
  // The owner's form: a person is its own representative, so the representative's fields hide for one.
  window.Alpine.data("partnerOwnerForm", (initial) => ({
    ownerType: initial || "",
    get isEntity() {
      return this.ownerType !== "individual";
    },
    pick(event) {
      if (event.target.name === "owner_type") this.ownerType = event.target.value;
    },
    // The chosen type's card is drawn selected (the theme's .el-radio-card.on).
    cardClass(value) {
      return this.ownerType === value ? "on" : "";
    },
  }));
});

// Unfold's app.js writes a chosen file's name into the first text field three levels above any file input (a helper
// for its own file widget): here that is the station's name. Its marker tells it the input is taken care of. This
// listener comes before app.js's (that script loads after the head's), so it runs first.
document.addEventListener("DOMContentLoaded", () => {
  for (const input of document.querySelectorAll("input[type=file]")) {
    input.hasChangeListener = true;
  }
});
