// "Change order" (templates/admin/radio_crestin/announcement/reorder.html): drag a row with the mouse, or move it
// with its arrow buttons (Alt + ↑ / ↓ on a focused arrow too); every move renumbers the rows' hidden positions, so
// "Save order" posts the order shown. Without this script each arrow posts and moves its row at once.
(function () {
  'use strict';

  function setUp(form) {
    var body = form.querySelector('[data-reorder-rows]');
    if (!body) return;
    var live = form.querySelector('[data-reorder-live]');
    var dragged = null;

    function rows() { return Array.prototype.slice.call(body.querySelectorAll('[data-reorder-row]')); }

    function renumber(moved) {
      var all = rows();
      all.forEach(function (row, index) {
        row.querySelector('[data-reorder-position]').value = String(index);
        row.querySelector('[data-reorder-index]').textContent = String(index + 1);
        row.querySelector('[data-reorder-move="up"]').disabled = index === 0;
        row.querySelector('[data-reorder-move="down"]').disabled = index === all.length - 1;
      });
      if (moved && live) live.textContent = moved.dataset.title + ': ' + form.dataset.moved + ' ' + (all.indexOf(moved) + 1);
    }

    function move(row, direction) {
      var sibling = direction === 'up' ? row.previousElementSibling : row.nextElementSibling;
      if (!sibling) return false;
      body.insertBefore(row, direction === 'up' ? sibling : sibling.nextElementSibling);
      renumber(row);
      return true;
    }

    form.addEventListener('click', function (event) {
      var button = event.target.closest('[data-reorder-move]');
      if (!button) return;
      event.preventDefault();
      var direction = button.dataset.reorderMove;
      move(button.closest('[data-reorder-row]'), direction);
      var again = button.disabled ? button.parentElement.querySelector('[data-reorder-move]:not([disabled])') : button;
      if (again) again.focus();
    });

    form.addEventListener('keydown', function (event) {
      if (!event.altKey || (event.key !== 'ArrowUp' && event.key !== 'ArrowDown')) return;
      var button = event.target.closest('[data-reorder-move]');
      if (!button) return;
      event.preventDefault();
      var direction = event.key === 'ArrowUp' ? 'up' : 'down';
      if (move(button.closest('[data-reorder-row]'), direction)) {
        var same = button.closest('[data-reorder-row]').querySelector('[data-reorder-move="' + direction + '"]');
        (same.disabled ? button : same).focus();
      }
    });

    body.addEventListener('dragstart', function (event) {
      dragged = event.target.closest && event.target.closest('[data-reorder-row]');
      if (!dragged) return;
      dragged.classList.add('opacity-50');
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', dragged.dataset.title || '');
    });
    body.addEventListener('dragover', function (event) {
      if (!dragged) return;
      var over = event.target.closest && event.target.closest('[data-reorder-row]');
      if (!over || over === dragged) return;
      event.preventDefault();
      var box = over.getBoundingClientRect();
      var after = event.clientY > box.top + box.height / 2;
      body.insertBefore(dragged, after ? over.nextElementSibling : over);
    });
    body.addEventListener('drop', function (event) { if (dragged) event.preventDefault(); });
    body.addEventListener('dragend', function () {
      if (!dragged) return;
      dragged.classList.remove('opacity-50');
      renumber(dragged);
      dragged = null;
    });
  }

  function init() { document.querySelectorAll('form[data-reorder]').forEach(setUp); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
