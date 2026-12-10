/* The admin theme's scripts: one bundle, loaded (deferred) before Alpine.js,
 * so the Alpine components register on "alpine:init". README.md lists them. */
import { initBoot } from "./theme.js";
import { drawer } from "./components/drawer.js";
import { menu } from "./components/menu.js";
import { initToasts } from "./components/toasts.js";
import { initWhen } from "./components/when.js";
import { initCopy } from "./components/copy.js";
import { initShell, sideNav } from "./components/shell.js";
import { initLive } from "./components/live.js";
import { bulk, initList, look } from "./components/list.js";
import { editCards, initKeepInPlace } from "./components/edit_cards.js";
import { editCard } from "./components/edit_card.js";
import { initMotion } from "./components/motion.js";
import { initCombo } from "./components/combo.js";
import { initDialogFocus } from "./components/dialog.js";
import { initA11y } from "./components/a11y.js";
import { initShowWhen } from "./components/show_when.js";
import { recordPicker } from "./components/record_picker.js";
import { exportFields, importFile } from "./components/exchange.js";
import { initFilterSearch } from "./components/filter_search.js";
import { initHtmxEvents } from "./components/htmx_events.js";
import { initStructuredInput } from "./components/structured_input.js";
import { initDiff } from "./components/diff.js";
import { registerCsp } from "./csp.js";

initBoot();
initHtmxEvents();
initToasts();
initWhen();
initCopy();
initShell();
initLive();
initList();
initMotion();
initCombo();
initDialogFocus();
initA11y();
initShowWhen();
initFilterSearch();
initKeepInPlace();
initStructuredInput();
initDiff();

document.addEventListener("alpine:init", () => {
  const Alpine = window.Alpine;
  registerCsp(Alpine);
  Alpine.data("elMenu", menu);
  Alpine.data("elDrawer", drawer);
  Alpine.data("elSideNav", sideNav);
  Alpine.data("elBulk", bulk);
  Alpine.data("elLook", look);
  Alpine.data("elEditCards", editCards);
  Alpine.data("elEditCard", editCard);
  Alpine.data("elImportFile", importFile);
  Alpine.data("elRecordPicker", recordPicker);
  Alpine.data("elExportFields", exportFields);
});
