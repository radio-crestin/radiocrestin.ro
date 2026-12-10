// Shared behavior for the SecretInput / SecretTextarea admin widgets:
// reveal-toggle and copy-to-clipboard. Uses event delegation so widgets in
// dynamically added inline forms work without re-initialization.
(function () {
  "use strict";

  function targetFor(button) {
    return document.getElementById(button.getAttribute("data-target-id"));
  }

  function setEyeState(button, masked) {
    button.querySelector(".secret-eye-open").classList.toggle("hidden", !masked);
    button.querySelector(".secret-eye-closed").classList.toggle("hidden", masked);
  }

  document.addEventListener("click", function (event) {
    var toggleButton = event.target.closest(".secret-toggle-btn");
    if (toggleButton) {
      var field = targetFor(toggleButton);
      if (!field) return;
      var masked;
      if (field.tagName === "TEXTAREA") {
        masked = field.classList.toggle("secret-masked");
      } else {
        field.type = field.type === "password" ? "text" : "password";
        masked = field.type === "password";
      }
      setEyeState(toggleButton, masked);
      return;
    }

    var copyButton = event.target.closest(".secret-copy-btn");
    if (copyButton) {
      var copyField = targetFor(copyButton);
      if (!copyField || !navigator.clipboard) return;
      navigator.clipboard.writeText(copyField.value).then(function () {
        var icon = copyButton.querySelector(".material-symbols-outlined");
        var original = icon.textContent;
        icon.textContent = "check";
        copyButton.classList.add("secret-copied");
        setTimeout(function () {
          icon.textContent = original;
          copyButton.classList.remove("secret-copied");
        }, 1500);
      });
    }
  });
})();
