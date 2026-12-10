// The public API reference (templates/radio_crestin/api_docs.html): Scalar draws the OpenAPI document named by
// the host element's data-url.
(function () {
    "use strict";
    var host = document.getElementById("radio-crestin-api-reference");
    if (!host || !window.Scalar) return;
    window.Scalar.createApiReference(host, {url: host.dataset.url});
})();
