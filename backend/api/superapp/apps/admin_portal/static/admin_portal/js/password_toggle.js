// PasswordToggleWidget (widgets/password_toggle.py): the eye shows or hides the value, the copy button copies it.
// One listener on the document (event delegation), so a widget that arrives later works too: in a drawer or a
// dialog (ui/containers.py), or in an inline row added in the form.
(function () {
  "use strict";

  function targetFor(button) {
    return document.getElementById(button.getAttribute("data-target-id"));
  }

  function toggle(button) {
    const field = targetFor(button);
    if (!field) return;
    const masked = field.type !== "password";
    field.type = masked ? "password" : "text";
    button.querySelector(".eye-open").classList.toggle("hidden", !masked);
    button.querySelector(".eye-closed").classList.toggle("hidden", masked);
  }

  function copy(button) {
    const field = targetFor(button);
    if (!field || !navigator.clipboard) return;
    navigator.clipboard.writeText(field.value)
      .then(() => {
        // Visual feedback that the copy worked, back after 1.5 seconds.
        const original = button.innerHTML;
        button.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-green-500" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7" /></svg>';
        setTimeout(() => {
          button.innerHTML = original;
        }, 1500);
      })
      .catch((error) => {
        console.error("Could not copy text: ", error);
      });
  }

  document.addEventListener("click", (event) => {
    const toggleButton = event.target.closest(".password-toggle-btn");
    if (toggleButton) {
      toggle(toggleButton);
      return;
    }
    const copyButton = event.target.closest(".copy-to-clipboard-btn");
    if (copyButton) copy(copyButton);
  });
})();
