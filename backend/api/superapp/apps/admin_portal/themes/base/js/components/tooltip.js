/* Tooltips (themes/dashboard/DESIGN_SYSTEM.md §9 "Tooltip"): an element with data-tip="words" shows them in a small
 * dark label after 300 ms of hover or keyboard focus, below it; one with data-tip-rail only while the sidebar is
 * the rail, to its right (the labels of the rail's icons); one with data-tip-right always to its right, also while
 * it is expanded (the sidebar's handle: aria-expanded is the sidebar's state, not a menu's). One shared label on
 * <body>, so the sidebar's clipping never cuts it; it is never interactive and screen readers skip it (the element
 * has its own name). It goes on leaving, a click, Esc and scrolling. */
const DELAY_MS = 300;
const GAP = 8;

let label = null;
let timer = 0;
let shownFor = null;

function tipElement() {
  if (!label) {
    label = document.createElement("div");
    label.className = "el-tip";
    label.setAttribute("aria-hidden", "true");
    document.body.append(label);
  }
  return label;
}

function host(target) {
  const element = target?.closest?.("[data-tip]");
  if (!element || !element.dataset.tip) return null;
  if (element.hasAttribute("data-tip-rail") && !element.closest(".el-rail")) return null;
  return element;
}

function place(element) {
  const tip = tipElement();
  const box = element.getBoundingClientRect();
  const right = element.hasAttribute("data-tip-rail") || element.hasAttribute("data-tip-right");
  tip.textContent = element.dataset.tip;
  tip.classList.toggle("el-tip-right", right);
  const width = tip.offsetWidth;
  const height = tip.offsetHeight;
  const left = right ? box.right + GAP : box.left + box.width / 2 - width / 2;
  const top = right ? box.top + box.height / 2 - height / 2 : box.bottom + GAP;
  tip.style.left = `${Math.round(Math.min(Math.max(GAP, left), window.innerWidth - width - GAP))}px`;
  tip.style.top = `${Math.round(Math.min(Math.max(GAP, top), window.innerHeight - height - GAP))}px`;
}

function show(element) {
  window.clearTimeout(timer);
  timer = window.setTimeout(() => {
    if (!element.isConnected) return;
    if (element.getAttribute("aria-expanded") === "true" && !element.hasAttribute("data-tip-right")) return;
    shownFor = element;
    place(element);
    tipElement().classList.add("show");
  }, DELAY_MS);
}

export function hideTip() {
  window.clearTimeout(timer);
  shownFor = null;
  label?.classList.remove("show");
}

export function initTooltips() {
  document.addEventListener("pointerover", (event) => {
    if (event.pointerType === "touch") return;
    const element = host(event.target);
    if (element && element !== shownFor) show(element);
    else if (!element) hideTip();
  });
  document.addEventListener("pointerout", (event) => {
    const element = host(event.target);
    if (element && !element.contains(event.relatedTarget)) hideTip();
  });
  document.addEventListener("focusin", (event) => {
    const element = host(event.target);
    if (element && element.matches(":focus-visible")) show(element);
  });
  document.addEventListener("focusout", hideTip);
  document.addEventListener("click", hideTip, true);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hideTip();
  });
  window.addEventListener("scroll", hideTip, { passive: true, capture: true });
}
