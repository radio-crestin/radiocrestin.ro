/* Django's own admin widgets in a drawer, a dialog or a new inline row: SelectFilter2 (filter_horizontal,
 * filter_vertical) and DateTimeShortcuts (the calendar and clock links of a date or time field kept with
 * `ui_native_dates = False`) set themselves up on the page's "load" only, which has passed when a container loads
 * their scripts. On Django's `formset:added` (containers.js sends it when a form with widget media shows,
 * container_inlines.js on a new row) the ones inside the event's target that aren't set up yet are: a select that
 * still has its `selectfilter` class, a field with no shortcuts after it. Django's inlines.js sets up its own rows
 * before it sends the event, so they are left as they are. A form's submit selects every chosen option first (as
 * SelectFilter2 does on the form, but before htmx reads the form's values). */

function setUpSelectFilters(root) {
  const selectFilter = window.SelectFilter;
  if (!selectFilter) return;
  for (const select of root.querySelectorAll("select.selectfilter, select.selectfilterstacked")) {
    selectFilter.init(select.id, select.dataset.fieldName, Number(select.dataset.isStacked) || 0);
  }
}

function hasShortcuts(input, shortcuts) {
  return input.nextElementSibling?.classList.contains(shortcuts.shortCutsClass);
}

function setUpDateShortcuts(root) {
  const shortcuts = window.DateTimeShortcuts;
  if (!shortcuts) return;
  for (const input of root.querySelectorAll("input[type=text]:is(.vDateField, .vTimeField)")) {
    if (hasShortcuts(input, shortcuts)) continue;
    if (input.classList.contains("vTimeField")) shortcuts.addClock(input);
    else shortcuts.addCalendar(input);
  }
}

function chooseAll(event) {
  const selectBox = window.SelectBox;
  if (!selectBox || !(event.target instanceof HTMLFormElement)) return;
  for (const chosen of event.target.querySelectorAll(".selector-chosen select[id$='_to']")) {
    selectBox.filter(chosen.id, "");
    selectBox.select_all(chosen.id);
  }
}

function onFormsetAdded(event) {
  if (!(event.target instanceof Element)) return;
  setUpSelectFilters(event.target);
  setUpDateShortcuts(event.target);
}

export function initDjangoWidgets() {
  document.addEventListener("formset:added", onFormsetAdded);
  document.addEventListener("submit", chooseAll, true);
}
