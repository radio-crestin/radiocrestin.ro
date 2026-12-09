// The composer: bold and italic only. Pasted text arrives as plain text; dropped files are attached.
(function () {
  const editor = document.querySelector('[data-mail-editor]');
  if (!editor) return;
  const form = editor.closest('form');
  const input = document.getElementById(editor.dataset.input);
  const files = form.querySelector('input[type="file"]');

  document.querySelectorAll('[data-mail-command]').forEach((button) => {
    button.addEventListener('click', () => {
      editor.focus();
      document.execCommand(button.dataset.mailCommand);
    });
  });

  editor.addEventListener('paste', (event) => {
    event.preventDefault();
    document.execCommand('insertText', false, event.clipboardData.getData('text/plain'));
  });

  editor.addEventListener('dragover', (event) => event.preventDefault());
  editor.addEventListener('drop', (event) => {
    event.preventDefault();
    if (files && event.dataTransfer.files.length) {
      files.files = event.dataTransfer.files;
      files.dispatchEvent(new Event('change'));
    }
  });

  // A reply starts in the message, above the quote; a new email or a forward starts at "To".
  const to = form.querySelector('input[name="to"]');
  if (to && !to.value.trim()) {
    to.focus();
  } else {
    editor.focus();
    const caret = document.createRange();
    caret.setStart(editor.firstElementChild || editor, 0);
    caret.collapse(true);
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(caret);
  }

  form.addEventListener('submit', () => {
    input.value = editor.innerHTML;
  });
})();
