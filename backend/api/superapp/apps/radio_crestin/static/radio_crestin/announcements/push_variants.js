// The variants of an announcement's notification in its form (templates/admin/radio_crestin/announcement/
// push_variants_inline.html): each is headed by the letter it will have in the results ("Variant B"), a new one too;
// one marked to be deleted has none.
(function () {
  'use strict';

  function nameVariants(group) {
    var letter = 'A'.charCodeAt(0);
    group.querySelectorAll('.form-group:not(.empty-form)').forEach(function (variant) {
      var title = variant.querySelector('h3 strong');
      var deleted = variant.querySelector('input[name$="-DELETE"]');
      if (!title) return;
      var gone = deleted && deleted.checked;
      if (!gone) letter += 1;
      var text = group.dataset.variantTitle.replace('*', gone ? '' : String.fromCharCode(letter)).trim();
      if (title.textContent !== text) title.textContent = text;
    });
  }

  function setUp() {
    document.querySelectorAll('[data-variant-title]').forEach(function (group) {
      nameVariants(group);
      if (group.hasAttribute('data-named')) return;
      group.setAttribute('data-named', '');
      new MutationObserver(function () { nameVariants(group); }).observe(group, { childList: true, subtree: true });
      group.addEventListener('change', function () { nameVariants(group); });
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setUp);
  else setUp();
  document.addEventListener('htmx:afterSettle', setUp); // the form in a drawer
})();
