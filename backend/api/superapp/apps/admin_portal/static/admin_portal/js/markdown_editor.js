/* Initialize EasyMDE on every textarea rendered by MarkdownEditorWidget.
 * The editor shows raw markdown by default; the toolbar's eye / columns
 * buttons toggle preview and side-by-side rendering. */
(function () {
    "use strict";

    // The preview shows text someone else may have written: it keeps only the tags and attributes markdown itself
    // makes, with http, https and mailto links, so raw HTML (and Alpine x-* directives, which the theme's Alpine
    // would run) never reaches the page of whoever previews it.
    var PREVIEW_TAGS = /^(a|blockquote|br|code|del|em|h[1-6]|hr|img|input|li|ol|p|pre|strong|table|tbody|td|th|thead|tr|ul)$/;
    var PREVIEW_ATTRIBUTES = {
        a: ["href", "title", "target"], img: ["src", "alt", "title"], ol: ["start"],
        input: ["type", "checked", "disabled"], th: ["align"], td: ["align"],
    };
    var DROPPED_WITH_CONTENT = /^(script|style|template|iframe|object|embed|svg|math|textarea|select|button|form)$/;

    function isSafeUrl(value) {
        try {
            return ["http:", "https:", "mailto:"].indexOf(new URL(value, document.baseURI).protocol) !== -1;
        } catch (e) {
            return false;
        }
    }

    function keepsAttribute(element, attribute) {
        var allowed = PREVIEW_ATTRIBUTES[element.localName] || [];
        var isUrl = attribute.name === "href" || attribute.name === "src";
        return allowed.indexOf(attribute.name) !== -1 && (!isUrl || isSafeUrl(attribute.value));
    }

    // Children first (reverse document order), so an unwrapped element hands over children already cleaned.
    function sanitizePreview(html) {
        var body = new DOMParser().parseFromString(html, "text/html").body;
        Array.from(body.querySelectorAll("*")).reverse().forEach(function (element) {
            var tag = element.localName;
            if (DROPPED_WITH_CONTENT.test(tag) || (tag === "input" && element.getAttribute("type") !== "checkbox")) {
                element.remove();
            } else if (!PREVIEW_TAGS.test(tag)) {
                element.replaceWith.apply(element, Array.from(element.childNodes));
            } else {
                Array.from(element.attributes).forEach(function (attribute) {
                    if (!keepsAttribute(element, attribute)) {
                        element.removeAttribute(attribute.name);
                    }
                });
            }
        });
        return body;
    }

    // EasyMDE's own HTML, after all its processing (renderingConfig.sanitizerFunction runs before some of it), is
    // cleaned and put in as nodes: returning null tells EasyMDE not to set innerHTML itself.
    function renderPreview(markdownText, preview) {
        var body = sanitizePreview(this.parent.markdown(markdownText));
        preview.replaceChildren.apply(preview, Array.from(body.childNodes));
        return null;
    }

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
        var editor = new EasyMDE({
            element: textarea,
            autoDownloadFontAwesome: false,
            spellChecker: false,
            nativeSpellcheck: true,
            forceSync: true,
            status: ["lines", "words"],
            minHeight: Math.max(rows * 1.4, 8) + "em",
            previewRender: renderPreview,
            toolbar: [
                "bold", "italic", "heading", "|",
                "unordered-list", "ordered-list", "quote", "code", "link", "|",
                "preview", "side-by-side", "fullscreen",
            ],
        });
        // Alpine leaves the editor alone: nothing its preview shows is ever read as a directive.
        editor.codemirror.getWrapperElement().parentNode.setAttribute("x-ignore", "");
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
