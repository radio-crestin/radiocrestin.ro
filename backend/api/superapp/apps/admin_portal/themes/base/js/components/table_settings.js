/* elTableSettings (themes/base/templates/ui/list/table_settings.html; ui/columns.py): the list's "Table settings" popover. A box,
 * "Wrap cells" or a column dragged into another place (mouse, or Alt + ↑ / ↓ on its box) is saved at once (a POST
 * that answers 204, X-UI-Instant) and the results are fetched again behind the open popover ("Wrap cells" shows at
 * once). Rows per page and "Reset to default" fetch the results too; the popover's own links keep the list's
 * current address. */
import { menu } from "./menu.js";
import { say, sortable } from "./list_views.js";

function refreshResults() {
  if (!window.htmx || !document.getElementById("ui-results")) return;
  window.htmx.ajax("GET", window.location.pathname + window.location.search, { target: "#ui-results", swap: "outerHTML" });
}

export function tableSettings() {
  return {
    ...menu(),
    built: false, // its contents are made when it first opens (table_settings.html <template x-if>)
    init() {
      window.addEventListener("ui-container-open", () => { this.open = false; });
    },
    build() {
      if (this.built) return;
      this.built = true;
      this.$nextTick(() => window.htmx?.process(this.$refs.pop));
      this.$nextTick(() => sortable(this.$refs.cols, {
        item: ".el-tset-col",
        axis: "y",
        handleKey: (el) => el.matches("input[data-movable]"),
        announce: (col) => say(`${this.$root.dataset.moved || ""}: ${col.textContent.trim()}`),
        onChange: () => this.send(new FormData(this.$refs.form)),
      }));
    },
    toggle() {
      this.build();
      this.open ? this.close() : (this.open = true);
    },
    openAndFocus() {
      this.build();
      this.open = true;
      this.$nextTick(() => this.items()[0]?.focus());
    },
    save(event) {
      if (event.target.name === "wrap") document.getElementById("result_list")?.classList.toggle("is-wrap", event.target.checked);
      this.send(new FormData(this.$refs.form));
    },
    send(data) {
      return fetch(window.location.pathname + window.location.search, {
        method: "POST",
        body: data,
        credentials: "same-origin",
        headers: { "X-UI-Instant": "1" },
      }).then((response) => {
        if (response.ok) refreshResults();
      });
    },
    submitted(event) {
      event.preventDefault();
      this.send(new FormData(this.$refs.form));
    },
    reset(event) {
      event.preventDefault();
      this.send(new FormData(event.target)).then(() => {
        this.close(true);
        // The boxes and the order come back from the server: the page's tools are drawn again.
        window.location.reload();
      });
    },
    perPage(event) {
      event.preventDefault();
      const url = new URL(window.location.href);
      const link = event.currentTarget;
      link.parentElement.querySelectorAll("[aria-current]").forEach((other) => other.removeAttribute("aria-current"));
      link.setAttribute("aria-current", "true");
      url.searchParams.set("per", link.dataset.per);
      url.searchParams.delete("p");
      this.close();
      if (!window.htmx) {
        window.location.href = url.toString();
        return;
      }
      window.htmx.ajax("GET", url.pathname + url.search, { target: "#ui-results", swap: "outerHTML", headers: { "X-UI-Push": "1" } });
    },
  };
}
