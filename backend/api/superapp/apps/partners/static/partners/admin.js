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

// The sign-up's password rules (partners/access/set_password.html, forms PartnerPasswordForm.password_rules): each
// ticks as the partner types; one that fails once something is typed turns red. The server still checks every rule
// (Django's validators: these are a guide, never the check). A rule the page can't judge ticks with the others met
// and the password not among a few of the most common ones.
(() => {
  const COMMON = ["password", "parola", "parola123", "12345678", "123456789", "1234567890", "qwerty", "qwertyuiop",
    "iloveyou", "radiocrestin", "11111111", "00000000", "abcdefgh", "password1", "parolamea"];

  function similar(password, email) {
    const value = password.toLowerCase();
    const parts = email.toLowerCase().split(/[@.+_-]/).filter((part) => part.length >= 3);
    return parts.some((part) => value.includes(part) || (value.length >= 3 && part.includes(value)));
  }

  function check(list) {
    const input = document.getElementById(list.dataset.for);
    const email = document.getElementById(list.dataset.email);
    if (!input) return;
    const update = () => {
      const password = input.value;
      const typed = password.length > 0;
      const results = {};
      for (const item of list.querySelectorAll("[data-rule]")) {
        const rule = item.dataset.rule;
        let met = false;
        if (rule === "length") met = password.length >= Number(item.dataset.min || 8);
        else if (rule === "numeric") met = typed && !/^\d+$/.test(password);
        else if (rule === "similar") met = typed && !similar(password, email ? email.value : "");
        results[rule] = met;
        item.dataset.met = met ? "1" : "0";
      }
      for (const item of list.querySelectorAll("[data-rule]")) {
        const rule = item.dataset.rule;
        let met = item.dataset.met === "1";
        if (rule === "common" || rule === "other") {
          met = typed && Object.entries(results).every(([key, value]) => key === rule || value)
            && !COMMON.includes(password.toLowerCase());
        }
        item.classList.toggle("is-met", met);
        item.classList.toggle("is-unmet", typed && !met && rule !== "length" && rule !== "common" && rule !== "other");
      }
    };
    input.addEventListener("input", update);
    if (email) email.addEventListener("input", update);
    update();
  }

  const start = () => document.querySelectorAll("[data-password-rules]").forEach(check);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
})();
