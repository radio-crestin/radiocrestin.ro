// The partner pages' Alpine components in the admin (Alpine's CSP build: logic lives here, templates only name it).
// A plain script in the page's head ({{ form.media }}): it runs before Alpine starts, so it registers on "alpine:init".
document.addEventListener("alpine:init", () => {
  // The owner's form: a person is its own representative, so the representative's fields hide for one; the fields
  // whose meaning changes with the type ("Denumirea organizației" / "Numele și prenumele") take its words at once.
  window.Alpine.data("partnerOwnerForm", (initial) => ({
    ownerType: initial || "",
    wording: {},
    init() {
      this.wording = JSON.parse(this.$el.dataset.ownerWording || "{}");
    },
    get isEntity() {
      return this.ownerType !== "individual";
    },
    pick(event) {
      if (event.target.name !== "owner_type") return;
      this.ownerType = event.target.value;
      this.reword();
    },
    // Each field's label, placeholder and hint for the chosen type, as the server draws them (forms OWNER_WORDING);
    // a field showing an error keeps it in place of the hint.
    reword() {
      for (const words of Object.values(this.wording)) {
        const [label, placeholder, hint] = words[this.ownerType] || words[""];
        const input = document.getElementById(words.id);
        if (!input) continue;
        input.placeholder = placeholder;
        const labelElement = this.$el.querySelector(`label[for="${words.id}"]`);
        if (labelElement) labelElement.textContent = label;
        const hintElement = document.getElementById(`${words.id}_helptext`);
        if (hintElement) hintElement.textContent = hint;
      }
    },
    // The chosen type's card is drawn selected (the theme's .el-radio-card.on).
    cardClass(value) {
      return this.ownerType === value ? "on" : "";
    },
  }));
});
