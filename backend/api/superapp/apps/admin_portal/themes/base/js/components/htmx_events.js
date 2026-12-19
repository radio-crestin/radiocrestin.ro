/* Unfold 0.111 writes its htmx listeners with htmx 4's event names
 * (x-on:htmx:after:request on a tab's dialog action, "htmx:after:swap" in
 * unfold/js/app.js for paged inlines); the theme runs htmx 2, whose events
 * are htmx:afterRequest and htmx:afterSwap. Each of those is sent again under
 * the htmx 4 name, on the same element, so Unfold's templates the theme
 * doesn't override keep working. */
const NAMES = {
  "htmx:afterRequest": "htmx:after:request",
  "htmx:afterSwap": "htmx:after:swap",
};

export function initHtmxEvents() {
  for (const [from, to] of Object.entries(NAMES)) {
    document.addEventListener(from, (event) => {
      event.target.dispatchEvent(new CustomEvent(to, { bubbles: true, detail: event.detail }));
    });
  }
}
