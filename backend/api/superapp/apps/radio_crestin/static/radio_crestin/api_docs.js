// The public API reference (templates/radio_crestin/api_docs.html): Scalar draws the OpenAPI document named by
// the host element's data-url. Like the admin's (api_docs SCALAR_DEFAULTS): no telemetry, AI agent, MCP or
// Scalar's developer toolbar, which call Scalar's servers; readers keep test requests and code samples.
(function () {
    "use strict";
    var host = document.getElementById("radio-crestin-api-reference");
    if (!host || !window.Scalar) return;
    window.Scalar.createApiReference(host, {
        url: host.dataset.url,
        withDefaultFonts: false,
        showDeveloperTools: "never",
        telemetry: false,
        agent: {disabled: true},
        mcp: {disabled: true},
    });
})();
