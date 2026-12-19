/* An owner's stations (widgets/owner_stations.py): the list under the selector follows what it has ticked, and each
 * row's "Remove" unticks its station (the selector's button says so at once: it listens for "change"). Set up on the
 * page, and again for a form a dialog or drawer brings ("formset:added": admin_portal containers.js). */
(function () {
  "use strict";

  function setUp(root) {
    if (root.dataset.ready) return;
    const select = root.querySelector("select");
    const list = root.querySelector("[data-list]");
    const empty = root.querySelector("[data-empty]");
    if (!select || !list) return;
    root.dataset.ready = "";
    const words = root.dataset.removeWords || "Remove %(name)s";

    function row(option) {
      const item = document.createElement("li");
      item.className = "rc-os-item";
      item.dataset.value = option.value;
      const name = document.createElement("span");
      name.className = "rc-os-name";
      name.textContent = option.text.trim();
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "rc-os-remove";
      remove.setAttribute("aria-label", words.replace("%(name)s", option.text.trim()));
      remove.title = remove.getAttribute("aria-label");
      remove.textContent = "×";
      remove.addEventListener("click", () => {
        const next = item.nextElementSibling || item.previousElementSibling;
        option.selected = false;
        select.dispatchEvent(new Event("input", { bubbles: true }));
        select.dispatchEvent(new Event("change", { bubbles: true }));
        (next && next.querySelector("button")) ? next.querySelector("button").focus() : root.querySelector("button")?.focus();
      });
      item.append(name, remove);
      return item;
    }

    function draw() {
      const chosen = [...select.options].filter((option) => option.selected && option.value !== "");
      list.replaceChildren(...chosen.map(row));
      if (empty) empty.hidden = chosen.length > 0;
    }

    select.addEventListener("change", draw);
    draw();
  }

  function setUpAll() {
    document.querySelectorAll("[data-owner-stations]").forEach(setUp);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setUpAll);
  else setUpAll();
  document.addEventListener("formset:added", setUpAll);
  document.addEventListener("htmx:afterSettle", setUpAll);
})();
