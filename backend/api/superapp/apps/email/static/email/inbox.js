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

  // A conversation with an email on its way: "Sending…", then "Sent", then "Delivered", without reloading.
  // A failed or bounced one reloads the page, which shows why and offers "Send again".
  const conversation = document.querySelector('[data-mail-status-url]');
  if (conversation) {
    const started = Date.now();
    const update = (item) => {
      const chip = conversation.querySelector(`[data-mail-status="${item.id}"]`);
      if (!chip || !chip.hasAttribute('data-mail-waiting')) return false;
      if (item.status === 'failed' || item.status === 'bounced') return true;
      chip.className = `mail-status is-${item.status}`;
      chip.querySelector('[data-mail-status-label]').textContent = item.label;
      chip.toggleAttribute('data-mail-waiting', item.waiting);
      return false;
    };
    const poll = async () => {
      if (!conversation.querySelector('[data-mail-waiting]')) return;
      try {
        const response = await fetch(conversation.dataset.mailStatusUrl, { headers: { Accept: 'application/json' } });
        const { emails } = await response.json();
        if (emails.map(update).some(Boolean)) {
          window.location.reload();
          return;
        }
      } catch (error) {
        // Offline for a moment: try again on the next tick.
      }
      const elapsed = Date.now() - started;
      if (elapsed < 180000) window.setTimeout(poll, elapsed < 20000 ? 1000 : 4000);
    };
    window.setTimeout(poll, 700);
  }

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
