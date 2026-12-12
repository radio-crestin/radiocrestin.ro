// The composer (templates/admin/email/inbox/compose.html): bold and italic only; pasted text arrives as plain
// text; dropped or chosen files are listed before sending; Cc and Bcc open on demand; ⌘/Ctrl+Enter sends.
(function () {
  const editor = document.querySelector('[data-mail-editor]');
  if (!editor) return;
  const form = editor.closest('form');
  const input = document.getElementById(editor.dataset.input);
  const files = form.querySelector('input[type="file"]');
  const chosen = form.querySelector('[data-mail-chosen]');

  form.querySelectorAll('[data-mail-command]').forEach((button) => {
    button.addEventListener('click', () => {
      editor.focus();
      document.execCommand(button.dataset.mailCommand);
    });
  });

  form.querySelectorAll('[data-mail-reveal]').forEach((button) => {
    button.addEventListener('click', () => {
      const row = form.querySelector(`[data-mail-row="${button.dataset.mailReveal}"]`);
      row.hidden = false;
      button.hidden = true;
      row.querySelector('input').focus();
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

  if (files && chosen) {
    files.addEventListener('change', () => {
      chosen.querySelectorAll('[data-mail-new]').forEach((item) => item.remove());
      [...files.files].forEach((file) => {
        const item = document.createElement('li');
        item.className = 'mail-file is-chip';
        item.dataset.mailNew = '';
        const name = document.createElement('span');
        name.className = 'mail-file-name';
        name.textContent = file.name;
        const size = document.createElement('span');
        size.className = 'mail-file-size';
        size.textContent = `${Math.max(1, Math.round(file.size / 1024))} KB`;
        item.append(name, size);
        chosen.append(item);
      });
    });
  }

  // The shortcut's own key on a Mac.
  if (/Mac|iPhone|iPad/.test(navigator.platform)) {
    form.querySelectorAll('[data-mail-mod]').forEach((key) => { key.textContent = '⌘ ↵'; });
  }
  form.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      form.querySelector('button[value="send"]').click();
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
