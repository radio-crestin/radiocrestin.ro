// The inbox list: "select all" and the toolbar that acts on the checked conversations.
// The composer's Cc/Bcc lines open on demand; chosen files are listed before sending.
(function () {
  document.querySelectorAll('[data-mail-list]').forEach((list) => {
    list.classList.add('is-enhanced');
    const all = list.querySelector('[data-mail-select-all]');
    const bulk = list.querySelector('[data-mail-bulk]');
    const boxes = () => [...list.querySelectorAll('input[name="thread"]')];
    const refresh = () => {
      const checked = boxes().filter((box) => box.checked);
      boxes().forEach((box) => box.closest('.mail-row').classList.toggle('is-selected', box.checked));
      if (bulk) bulk.classList.toggle('is-active', checked.length > 0);
      if (all) {
        all.checked = checked.length > 0 && checked.length === boxes().length;
        all.indeterminate = checked.length > 0 && checked.length < boxes().length;
      }
    };
    if (all) all.addEventListener('change', () => { boxes().forEach((box) => { box.checked = all.checked; }); refresh(); });
    list.addEventListener('change', (event) => { if (event.target.name === 'thread') refresh(); });
    refresh();
  });

  document.querySelectorAll('[data-mail-reveal]').forEach((button) => {
    button.addEventListener('click', () => {
      const row = document.querySelector(`[data-mail-row="${button.dataset.mailReveal}"]`);
      row.hidden = false;
      button.hidden = true;
      row.querySelector('input').focus();
    });
  });

  const chosen = document.querySelector('[data-mail-chosen]');
  const picker = document.querySelector('[data-mail-composer] input[type="file"]');
  if (chosen && picker) {
    picker.addEventListener('change', () => {
      chosen.querySelectorAll('[data-mail-new]').forEach((item) => item.remove());
      [...picker.files].forEach((file) => {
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
})();
