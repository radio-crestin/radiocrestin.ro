/* elDrawer (ui/components/drawer.html): a panel of the page's own content, from the right, opened by the window
 * event "ui-open" with its id, closed by Esc, × or the scrim. The containers (containers.js) share its pieces: the
 * page's scroll lock, the focusable controls and the Tab ring.
 *
 * It keeps the keyboard focus itself, not with Alpine's x-trap:
 * on open the focus moves in ([data-autofocus], else the first control), Tab
 * and Shift+Tab stay inside, focus that lands outside comes back in, and on
 * close it goes back to what opened it. Everything happens while it is open
 * only, so an Esc right after opening closes it and the opener has the focus
 * (x-trap started its trap 15 ms after showing, also on a drawer closed by
 * then, and kept the focus in it). The page behind doesn't scroll meanwhile.
 * While one is open, <html> has the class el-overlay (shell.js reads it: no
 * single-key shortcuts under it). lockScroll() / unlockScroll() are shared
 * with the phone's sidebar drawer (shell.js). */
const FOCUSABLE = [
  "a[href]", "button:not([disabled])", "input:not([disabled]):not([type=hidden])",
  "select:not([disabled])", "textarea:not([disabled])", "summary",
  "[tabindex]:not([tabindex='-1'])", "[contenteditable='true']",
].join(",");

export function focusables(panel) {
  return [...panel.querySelectorAll(FOCUSABLE)].filter((el) => el.checkVisibility() && !el.closest("[inert]"));
}

/* Tab and Shift+Tab go round inside `panel`. */
export function tabRing(panel, event) {
  const items = focusables(panel);
  if (items.length === 0) {
    event.preventDefault();
    return;
  }
  const first = items[0];
  const last = items[items.length - 1];
  const at = document.activeElement;
  if (event.shiftKey && (at === first || !panel.contains(at))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (at === last || !panel.contains(at))) {
    event.preventDefault();
    first.focus();
  }
}

const SETTLE_FRAMES = 30; // about half a second: longer than its slide
let locked = 0; // open drawers holding the page's scroll
let before = null;

/* The page keeps its place: base.css reserves the scrollbar's gutter (scrollbar-gutter: stable), which stays while
 * the page can't scroll. Only where a stylesheet gave that up does the scrollbar's width become padding instead (as
 * Alpine's x-trap.noscroll does); both at once would narrow the page by the scrollbar. */
export function lockScroll() {
  if (locked++ > 0) return;
  const html = document.documentElement;
  const bar = window.innerWidth - html.clientWidth;
  const gutter = window.getComputedStyle(html).scrollbarGutter;
  const gutterKept = Boolean(gutter) && gutter !== "auto";
  before = { overflow: html.style.overflow, paddingRight: html.style.paddingRight };
  html.style.overflow = "hidden";
  html.classList.add("el-overlay");
  if (bar > 0 && !gutterKept) html.style.paddingRight = `${bar}px`;
}

export function unlockScroll() {
  if (locked === 0 || --locked > 0) return;
  const html = document.documentElement;
  html.style.overflow = before?.overflow ?? "";
  html.style.paddingRight = before?.paddingRight ?? "";
  html.classList.remove("el-overlay");
}

export function drawer(id, startOpen) {
  return {
    id,
    open: false,
    opener: null,
    init() {
      if (startOpen) this.show();
    },
    destroy() {
      if (this.open) unlockScroll();
    },
    show() {
      if (this.open) return;
      const active = document.activeElement;
      this.opener = active && active !== document.body ? active : null;
      this.open = true;
      lockScroll();
      this.$nextTick(() => this.settle(SETTLE_FRAMES));
    },
    hide() {
      if (!this.open) return;
      this.open = false;
      unlockScroll();
      const back = this.opener;
      this.opener = null;
      if (back?.isConnected) back.focus({ preventScroll: true });
    },
    // Once it is drawn (x-show), and each frame while its slide runs: opened
    // again while it was still sliding out, the end of that slide hides it for a
    // moment and the focus drops. Only while it is open.
    settle(frames) {
      if (!this.open) return;
      this.focusIn();
      if (frames > 0) requestAnimationFrame(() => this.settle(frames - 1));
    },
    focusIn() {
      const panel = this.$refs.panel;
      if (!this.open || !panel || panel.contains(document.activeElement)) return;
      const marked = panel.querySelector("[data-autofocus]");
      const target = marked?.checkVisibility() ? marked : focusables(panel)[0];
      (target || panel).focus({ preventScroll: true });
    },
    tab(event) {
      if (this.open) tabRing(this.$refs.panel, event);
    },
    // Focus that lands on the page behind it (a click, a script) comes back in;
    // a dialog over it (confirming with the second factor) keeps its own.
    stray(event) {
      const panel = this.$refs.panel;
      if (!this.open || !panel || panel.contains(event.target)) return;
      if (event.target.closest?.("[role='dialog'], [aria-modal='true'], dialog")) return;
      this.focusIn();
    },
  };
}
