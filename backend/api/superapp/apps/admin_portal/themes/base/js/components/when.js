/* Relative times ({% when %}: <time data-ui-ago datetime="...">): written in
 * the page's language by the browser (Intl), the same words the server used,
 * and kept current every 30 seconds. The exact time stays in the title. */
const UNITS = [
  ["second", 45, 1],
  ["minute", 3600, 60],
  ["hour", 86400, 3600],
  ["day", 86400 * 7, 86400],
  ["week", 86400 * 30, 604800],
  ["month", Infinity, 2592000],
];

function text(format, iso) {
  const seconds = Math.round((Date.parse(iso) - Date.now()) / 1000);
  const size = Math.abs(seconds);
  const [unit, , length] = UNITS.find(([, limit]) => size < limit);
  return unit === "second" ? format.format(0, "second") : format.format(Math.round(seconds / length), unit);
}

export function initWhen() {
  const lang = document.documentElement.lang || "en";
  let format;
  try {
    // "6h ago" in English; other languages' narrow style ("vor 25 m", "-25 m")
    // reads like a code, their short one ("vor 25 Min.", "acum 25 min.")
    // doesn't (templatetags/ui.py relative).
    const style = lang.startsWith("en") ? "narrow" : "short";
    format = new Intl.RelativeTimeFormat(lang, { numeric: "auto", style });
  } catch (error) {
    return;
  }
  const refresh = () => {
    document.querySelectorAll("time[data-ui-ago]").forEach((el) => {
      const value = text(format, el.getAttribute("datetime"));
      if (el.textContent !== value) el.textContent = value;
    });
  };
  document.addEventListener("DOMContentLoaded", refresh);
  document.addEventListener("htmx:afterSettle", refresh);
  setInterval(refresh, 30000);
}
