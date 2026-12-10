/* The API docs page (api_docs/page.html): Scalar draws the OpenAPI documents listed in #api-docs-sources with the
 * options in #api-docs-config (read only and air-gapped by default, see documents.py SCALAR_DEFAULTS). Light or dark
 * follows the admin's <html class="dark">, also when it switches. */
(function () {
  "use strict";
  var host = document.getElementById("api-docs-reference");
  var sources = document.getElementById("api-docs-sources");
  var options = document.getElementById("api-docs-config");
  if (!host || !sources || !options || !window.Scalar) return;
  var root = document.documentElement;
  var mode = function () { return root.classList.contains("dark") ? "dark" : "light"; };
  var config = function () {
    return Object.assign({}, JSON.parse(options.textContent), {
      sources: JSON.parse(sources.textContent),
      forceDarkModeState: mode()
    });
  };
  host.textContent = "";
  var reference = window.Scalar.createApiReference(host, config());
  var shown = mode();
  new MutationObserver(function () {
    if (mode() === shown) return;
    shown = mode();
    reference.updateConfiguration(config());
  }).observe(root, {attributes: true, attributeFilter: ["class"]});
})();
