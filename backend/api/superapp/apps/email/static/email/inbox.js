// A conversation's page (templates/admin/email/inbox/conversation.html): an email on its way shows "Sending…",
// then "Sent", then "Delivered", without reloading; a failed or bounced one reloads the page, which shows why and
// offers "Send again".
(function () {
  const conversation = document.querySelector('[data-mail-status-url]');
  if (!conversation || !conversation.querySelector('[data-mail-waiting]')) return;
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
    if (!conversation.isConnected || !conversation.querySelector('[data-mail-waiting]')) return;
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
})();
