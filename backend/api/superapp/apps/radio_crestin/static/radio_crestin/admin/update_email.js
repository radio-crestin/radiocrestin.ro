// The station owner's update email page (admin/radio_crestin/stationowner/update_email.html): "Open in my email app"
// writes to the address as typed. A static file: the admin's Content Security Policy allows no inline script.
(() => {
  const to = document.getElementById("update-email-to");
  const link = document.getElementById("update-email-mailto");
  if (!to || !link) return;
  to.addEventListener("input", () => {
    link.href = `mailto:${encodeURIComponent(to.value.trim())}?subject=${encodeURIComponent(link.dataset.subject)}` +
      `&body=${encodeURIComponent(link.dataset.body)}`;
  });
})();
