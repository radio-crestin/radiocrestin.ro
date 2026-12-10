/* boot.js set the theme class before the first paint. Alpine's class binding
 * on <html> only removes classes it added itself, so hand the class over just
 * before Alpine starts (same task: no frame without it), and mark the page as
 * started for the CSS that hides Unfold's closed overlays until then. */
export function initBoot() {
  const html = document.documentElement;
  document.addEventListener("alpine:init", () => {
    const booted = html.getAttribute("data-ui-boot");
    if (booted) {
      html.classList.remove(booted);
      html.removeAttribute("data-ui-boot");
    }
  });
  document.addEventListener("alpine:initialized", () => {
    html.classList.add("ui-ready");
  });
}
