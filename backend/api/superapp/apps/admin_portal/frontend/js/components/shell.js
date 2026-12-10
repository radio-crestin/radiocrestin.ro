/* The shell's behaviour (admin/nav_sidebar.html, unfold/helpers/header.html).
 * elSideNav: the sidebar's links keep their scroll position from page to
 * page (sessionStorage), and fade at the edge where more links are hidden.
 * The search button says ⌘ K on a Mac. */
const KEY = "ui-side-scroll";

export function sideNav() {
  return {
    init() {
      try {
        const top = Number(sessionStorage.getItem(KEY) || 0);
        if (top) this.$el.scrollTop = top;
      } catch (error) {
        /* private mode: start at the top */
      }
      this.edges();
    },
    remember() {
      try {
        sessionStorage.setItem(KEY, String(this.$el.scrollTop));
      } catch (error) {
        /* not kept */
      }
      this.edges();
    },
    edges() {
      const el = this.$el;
      el.classList.toggle("more-above", el.scrollTop > 2);
      el.classList.toggle("more-below", el.scrollTop + el.clientHeight < el.scrollHeight - 2);
    },
  };
}

export function initShell() {
  document.addEventListener("DOMContentLoaded", () => {
    if (/Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)) {
      document.querySelectorAll(".js-mod-key").forEach((el) => {
        el.textContent = "⌘ K";
      });
    }
  });
}
