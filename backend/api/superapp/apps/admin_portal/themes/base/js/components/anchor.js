/* Popovers are placed by Alpine's x-anchor (Unfold's anchor plugin: Floating UI) only once they show.
 *
 * The plugin starts Floating UI's autoUpdate for every x-anchor as it initialises: it walks the popover's and its
 * button's ancestors reading their computed styles, then places the popover. Every closed menu of a page did so
 * while a boosted page came in, and each read made the browser compute the styles of the whole new page again: the
 * 28 row menus of a list took 400 ms before the page could show. Here the plugin's directive gets its button only
 * from the moment the popover first shows (x-show), so a closed popover costs nothing; once shown it is placed, and
 * follows its button, exactly as before. */
export function initLazyAnchors() {
  // Before the plugin's own "alpine:init" listener (on document) registers the directive.
  window.addEventListener("alpine:init", () => {
    const { Alpine } = window;
    const register = Alpine.directive.bind(Alpine);
    Alpine.directive = (name, callback) => register(name, name === "anchor" ? whenShown(Alpine, callback) : callback);
  }, { capture: true });
}

function whenShown(Alpine, directive) {
  return (el, data, utilities) => {
    if (!el.hasAttribute("x-show")) return directive(el, data, utilities);
    const shown = Alpine.reactive({ yet: false });
    const watch = new MutationObserver(() => {
      if (el.style.display !== "none") show();
    });
    function show() {
      shown.yet = true;
      watch.disconnect();
    }
    watch.observe(el, { attributes: true, attributeFilter: ["style"] });
    window.requestAnimationFrame(() => {
      if (el._x_isShown) show(); // one that starts open
    });
    utilities.cleanup(() => watch.disconnect());
    const evaluate = (expression) => (shown.yet ? utilities.evaluate(expression) : null);
    return directive(el, data, { ...utilities, evaluate });
  };
}
