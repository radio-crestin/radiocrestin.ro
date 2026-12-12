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
