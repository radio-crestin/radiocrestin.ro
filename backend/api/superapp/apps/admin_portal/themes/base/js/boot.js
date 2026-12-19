/* Runs in <head>, before the first paint: the theme the viewer chose (Unfold
 * 0.111 keeps it in localStorage "adminTheme" as a plain string: "light",
 * "dark" or "auto"), so a page never flashes light before turning dark. The
 * person's saved preference (data-ui-theme, from the server) is written there
 * first, so a new browser starts in it. Alpine's theme() binding takes over
 * once it starts (index.js removes our class just before). */
(function () {
  "use strict";
  var html = document.documentElement;
  if (html.classList.contains("dark") || html.classList.contains("light")) {
    return; // the theme is fixed in the settings (Unfold THEME)
  }
  var stored = html.getAttribute("data-ui-theme"); // the person's preference (server)
  var choice = stored || "auto";
  try {
    if (stored) {
      localStorage.setItem("adminTheme", stored); // Unfold reads it next
    }
    // A value an older version wrote as JSON ("\"dark\"") counts too.
    choice = (localStorage.getItem("adminTheme") || "auto").replace(/^"|"$/g, "");
    if (choice !== localStorage.getItem("adminTheme")) {
      localStorage.setItem("adminTheme", choice);
    }
  } catch (error) {
    // no storage (a private window): the preference, else the system's
  }
  var dark = choice === "dark" ||
    (choice !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  if (dark) {
    html.classList.add("dark");
    html.setAttribute("data-ui-boot", "dark");
  }
})();
