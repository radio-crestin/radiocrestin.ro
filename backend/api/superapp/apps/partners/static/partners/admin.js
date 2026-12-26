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
// (Django's validators: these are a guide, never the check).
// "Not a common password" is judged with the server's own list (views/access.py common_passwords), fetched once as the
// page opens and compared here, so the password never leaves the page before the form is sent. Until the list is here
// (or when it can't be fetched) the rule stays unticked, and so does a rule the page doesn't know ("other").
(() => {
  function similar(password, email) {
    const value = password.toLowerCase();
    const parts = email.toLowerCase().split(/[@.+_-]/).filter((part) => part.length >= 3);
    return parts.some((part) => value.includes(part) || (value.length >= 3 && part.includes(value)));
  }

  async function commonPasswords(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`common passwords: ${response.status}`);
    return new Set((await response.text()).split("\n"));
  }

  function check(list) {
    const input = document.getElementById(list.dataset.for);
    const email = document.getElementById(list.dataset.email);
    if (!input) return;
    let common = null; // the server's list, once it is here
    const update = () => {
      const password = input.value;
      const typed = password.length > 0;
      const met = {};
      const items = [...list.querySelectorAll("[data-rule]")];
      for (const { dataset: { rule, min } } of items) {
        if (rule === "length") met.length = password.length >= Number(min || 8);
        else if (rule === "numeric") met.numeric = typed && !/^\d+$/.test(password);
        else if (rule === "similar") met.similar = typed && !similar(password, email ? email.value : "");
      }
      // Judged once the other rules are met: until then the password is still being typed.
      const judged = typed && common !== null && Object.values(met).every(Boolean);
      const isCommon = judged && common.has(password.toLowerCase().trim()); // as CommonPasswordValidator compares
      met.common = judged && !isCommon;
      for (const item of items) {
        const { rule } = item.dataset;
        item.classList.toggle("is-met", Boolean(met[rule]));
        const failed = rule === "common" ? isCommon : typed && met[rule] === false && rule !== "length";
        item.classList.toggle("is-unmet", failed);
      }
    };
    input.addEventListener("input", update);
    if (email) email.addEventListener("input", update);
    update();
    if (list.dataset.common) {
      commonPasswords(list.dataset.common).then((passwords) => {
        common = passwords;
        update();
      }, () => {});
    }
  }

  const start = () => document.querySelectorAll("[data-password-rules]").forEach(check);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
})();
