/* Notifications (ui/shell/notifications.html, themes/base/templates/notifications/; DESIGN_SYSTEM.md §14).
 *
 * elBell: the bell's panel opens and closes (Esc and a click outside close it and give focus back to the bell); its
 * body loads the first time it opens, and again once a poll brought something new. A poll that brought something new
 * (HX-Trigger ui-notified) swings the bell once (not with reduced motion).
 *
 * initNotifications: the poll ([data-bell-poll], every 30 s while the tab is visible: live.js) sends the state it
 * last got as If-None-Match, so the server answers 304 while nothing changed, and polls at once when the tab comes
 * back after a while. A row that is a link ([data-notification-read]) marks itself read as it opens: a POST that
 * outlives the page (fetch keepalive), then the bell polls. */
import { reducedMotion } from "./common.js";

const POLL_MS = 30000;

function poll() {
  const element = document.querySelector("[data-bell-poll]");
  if (element) window.htmx?.trigger(element, "ui-bell-poll");
}

function csrfToken() {
  try {
    return JSON.parse(document.body.getAttribute("hx-headers") || "{}")["X-CSRFToken"] || "";
  } catch {
    return "";
  }
}

export function bell() {
  return {
    open: false,
    stale: true,
    toggle() {
      this.open ? this.close(true) : this.show();
    },
    show() {
      this.open = true;
      if (this.stale) this.load();
      this.$nextTick(() => this.$refs.pop.focus());
    },
    load() {
      this.stale = false;
      window.htmx?.trigger(this.$refs.panel, "ui-bell-load");
    },
    close(refocus = false) {
      if (!this.open) return;
      this.open = false;
      if (refocus) this.$refs.trigger.focus();
    },
    escape(event) {
      if (!this.open) return;
      event.preventDefault();
      event.stopPropagation(); // only the panel closes, not a dialog under it
      this.close(true);
    },
    leave(event) {
      // Focus left the bell and its panel (Tab past the last link): the panel closes.
      if (this.open && event.relatedTarget && !this.$root.contains(event.relatedTarget)) this.close();
    },
    ring() {
      if (this.open) this.load();
      else this.stale = true;
      if (reducedMotion()) return;
      const icon = this.$refs.icon;
      icon.classList.remove("is-ringing");
      void icon.offsetWidth; // restart the swing
      icon.classList.add("is-ringing");
    },
    rung() {
      this.$refs.icon.classList.remove("is-ringing");
    },
  };
}

function markRead(event) {
  const link = event.target.closest?.("a[data-notification-read][data-unread]");
  if (!link || (event.type === "auxclick" && event.button !== 1)) return;
  link.removeAttribute("data-unread");
  link.querySelector("[data-unread-dot]")?.remove();
  fetch(link.dataset.notificationRead, {
    method: "POST",
    keepalive: true,
    credentials: "same-origin",
    headers: { "X-CSRFToken": csrfToken(), "X-UI-Notification": "read" },
  }).then(poll, () => {});
}

export function initNotifications() {
  let polledAt = Date.now();
  document.addEventListener("htmx:configRequest", (event) => {
    if (!event.detail.elt?.hasAttribute?.("data-bell-poll")) return;
    const etag = document.getElementById("ui-bell-state")?.dataset.etag;
    if (etag) event.detail.headers["If-None-Match"] = `"${etag}"`;
    polledAt = Date.now();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && Date.now() - polledAt >= POLL_MS) poll();
  });
  document.addEventListener("click", markRead);
  document.addEventListener("auxclick", markRead);
}
