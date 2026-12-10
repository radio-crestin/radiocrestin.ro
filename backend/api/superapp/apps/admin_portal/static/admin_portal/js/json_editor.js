// The JSON editor of JSONFields (django-svelte-jsoneditor) under the Content Security Policy: its widget template
// (template_overrides/django_svelte_jsoneditor/widgets/svelte_jsoneditor.html) carries no inline script, only
// data-json-editor* attributes on the editor's container. This module starts every such editor, on the page and in
// HTML added later (an inline row, an htmx swap). The textarea keeps the value the form sends.
const started = new WeakSet();

async function start(container) {
  if (started.has(container)) return;
  started.add(container);
  const textarea = document.getElementById(container.dataset.jsonEditor);
  if (!textarea) return;
  const { JSONEditor } = await import(container.dataset.jsonEditorModule);
  const editor = new JSONEditor({
    target: container,
    props: {
      content: { text: textarea.value || undefined },
      onChange: (updatedContent) => {
        textarea.value = updatedContent.json ? JSON.stringify(updatedContent.json) : updatedContent.text;
      },
    },
  });
  editor.updateProps(JSON.parse(container.dataset.jsonEditorProps || "{}"));

  const fileInput = document.querySelector(`[data-json-editor-import="${CSS.escape(container.dataset.jsonEditor)}"]`);
  if (fileInput) {
    fileInput.addEventListener("change", async (event) => {
      const file = event.target.files[0];
      if (!file) return;
      try {
        const json = JSON.parse(await file.text());
        textarea.value = JSON.stringify(json);
        editor.set({ json });
      } catch (err) {
        alert(`Could not parse JSON file: ${err.message}`);
      }
    });
  }
}

function startAll(root) {
  if (root.matches?.("[data-json-editor]")) start(root);
  root.querySelectorAll?.("[data-json-editor]").forEach(start);
}

startAll(document);
new MutationObserver((mutations) => {
  for (const mutation of mutations) {
    mutation.addedNodes.forEach((node) => {
      if (node.nodeType === Node.ELEMENT_NODE) startAll(node);
    });
  }
}).observe(document.documentElement, { childList: true, subtree: true });
