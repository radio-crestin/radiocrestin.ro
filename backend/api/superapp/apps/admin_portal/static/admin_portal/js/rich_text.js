/* RichTextWidget (widgets/rich_text.py) in an inline row added in the browser by Django's inline script or unfold's.
 * Both copy the empty form's editor as Trix drew it: its toolbar, and an editor tied to another field or toolbar.
 * Django's keeps "__prefix__" in the editor's input attribute, so the editor writes to the empty form's field, and
 * renaming the editor renames that field (Trix's name property is its field's): the empty form's field then posts
 * under the new row's name and wins over it. unfold's copies the toolbar's id, so a second new row's editor answers
 * the first one's toolbar. The new row's editor is put back fresh, tied to its own field, drawing its own toolbar, and
 * the empty form's field gets its name back. The theme's own inline rows (themes/base/js/components/
 * container_inlines.js) start from a <template> and need none of this. */
(function () {
  "use strict";

  const DRAWN = ["input", "toolbar", "trix-id", "contenteditable", "role"]; // attributes Trix wrote, or a copy's
  const FIELD_ID = "wysiwyg-"; // unfold's template: the field's id is "wysiwyg-" + its name

  function renameBack(field) {
    if (field && field.id.includes("__prefix__")) field.name = field.id.slice(FIELD_ID.length);
  }

  function renew(box) {
    const field = box.querySelector(":scope > input[type=hidden]");
    const copied = box.querySelector("trix-editor");
    if (!field || !copied) return;
    renameBack(document.getElementById(copied.getAttribute("input")));
    box.querySelectorAll("trix-toolbar").forEach((toolbar) => toolbar.remove());
    const editor = document.createElement("trix-editor");
    for (const { name, value } of copied.attributes) {
      if (!DRAWN.includes(name)) editor.setAttribute(name, value);
    }
    editor.setAttribute("input", field.id);
    copied.replaceWith(editor);
  }

  document.addEventListener("formset:added", (event) => {
    event.target.querySelectorAll("[data-rich-text]").forEach(renew);
  });
})();
