/* Initialize EasyMDE on every textarea rendered by MarkdownEditorWidget.
 * The editor shows raw markdown by default; the toolbar's eye / columns
 * buttons toggle preview and side-by-side rendering. */
(function () {
    "use strict";

    // Injected last so it wins over every stylesheet, cached or not:
    // headings in prompt text render at normal size, bold only.
    function injectHeadingStyle() {
        if (document.getElementById("mde-heading-style")) {
            return;
        }
        var style = document.createElement("style");
        style.id = "mde-heading-style";
        style.textContent =
            ".EasyMDEContainer .CodeMirror .cm-header," +
            ".cm-s-easymde .cm-header-1,.cm-s-easymde .cm-header-2,.cm-s-easymde .cm-header-3," +
            ".cm-s-easymde .cm-header-4,.cm-s-easymde .cm-header-5,.cm-s-easymde .cm-header-6" +
            "{font-size:1em !important;line-height:inherit !important;font-weight:700;}" +
            ".editor-preview h1,.editor-preview h2,.editor-preview h3,.editor-preview h4," +
            ".editor-preview h5,.editor-preview h6,.editor-preview-side h1,.editor-preview-side h2," +
            ".editor-preview-side h3,.editor-preview-side h4,.editor-preview-side h5,.editor-preview-side h6" +
            "{font-size:1em !important;font-weight:700;margin:0.6em 0 0.25em;}";
        document.head.appendChild(style);
    }

    function initEditor(textarea) {
        if (textarea.dataset.mdeInitialized === "true") {
            return;
        }
        // Skip the hidden template row of dynamic formsets.
        if (textarea.id.indexOf("__prefix__") !== -1 || textarea.closest(".empty-form")) {
            return;
        }
        textarea.dataset.mdeInitialized = "true";

        var rows = parseInt(textarea.getAttribute("rows") || "12", 10);
        new EasyMDE({
            element: textarea,
            autoDownloadFontAwesome: false,
            spellChecker: false,
            nativeSpellcheck: true,
            forceSync: true,
            status: ["lines", "words"],
            minHeight: Math.max(rows * 1.4, 8) + "em",
            toolbar: [
                "bold", "italic", "heading", "|",
                "unordered-list", "ordered-list", "quote", "code", "link", "|",
                "preview", "side-by-side", "fullscreen",
            ],
        });
    }

    function initAll(root) {
        injectHeadingStyle();
        (root || document).querySelectorAll("textarea[data-markdown-editor]").forEach(initEditor);
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", function () {
            initAll(document);
        });
    } else {
        initAll(document);
    }

    // Django admin fires this when an inline formset row is added.
    document.addEventListener("formset:added", function (event) {
        if (event.target) {
            initAll(event.target);
        }
    });
})();
