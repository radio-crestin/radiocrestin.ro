/* elChart (themes/base/templates/components/charts/line.html, bar.html): the hover crosshair (lines) or band (bars), each
 * series' dot, and the tooltip: the point's date, a row per series (colour square, name, value) and the total.
 * Arrow keys move point by point while the chart has the focus (Home / End: the ends, Esc: hide), and a live region
 * reads the point. Every text comes formatted from the server (data-chart, components/charts/base.py
 * tooltip_data): nothing here formats a number or a date. The tooltip is built with textContent only. */
const VIEW_W = 1000;

function row(color, name, value, extra) {
  const line = document.createElement("div");
  line.className = `el-chart-tip-row${extra ? ` ${extra}` : ""}`;
  if (color) {
    const key = document.createElement("i");
    key.className = `el-chart-key el-c-${color}`;
    line.append(key);
  }
  const label = document.createElement("span");
  label.textContent = name;
  const amount = document.createElement("b");
  amount.textContent = value;
  line.append(label, amount);
  return line;
}

export function chart() {
  return {
    at: -1,
    data: null,
    init() {
      try {
        this.data = JSON.parse(this.$root.dataset.chart || "null");
      } catch {
        this.data = null;
      }
    },
    count() {
      return this.data ? this.data.n : 0;
    },
    bars() {
      return this.data && this.data.kind === "bar";
    },
    // The plot's height in the units of the data's y (its viewBox): a dot sits in percent of it, so a plot that
    // stretches (a dashboard's taller card) keeps its dots on the line.
    plotHeight() {
      return this.$root.querySelector(".el-chart-svg")?.viewBox.baseVal.height || 1;
    },
    // Where point i sits across the plot, 0 to 1 (components/charts/scale.py point_x, band).
    position(i) {
      const n = this.count();
      if (this.bars()) return (i + 0.5) / n;
      return n > 1 ? i / (n - 1) : 0.5;
    },
    indexAt(event) {
      const box = this.$refs.plot.getBoundingClientRect();
      const fraction = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
      const n = this.count();
      if (this.bars()) return Math.min(n - 1, Math.floor(fraction * n));
      return n > 1 ? Math.round(fraction * (n - 1)) : 0;
    },
    move(event) {
      if (this.count()) this.show(this.indexAt(event), false);
    },
    enter() {
      if (this.count()) this.show(this.at >= 0 ? this.at : this.count() - 1, true);
    },
    leave() {
      this.$root.classList.remove("is-hover");
    },
    key(event) {
      const n = this.count();
      if (!n) return;
      const keys = { ArrowRight: this.at + 1, ArrowLeft: this.at - 1, Home: 0, End: n - 1 };
      if (event.key === "Escape") {
        this.leave();
        return;
      }
      if (!(event.key in keys)) return;
      event.preventDefault();
      this.show(Math.min(n - 1, Math.max(0, keys[event.key])), true);
    },
    show(i, announce) {
      const data = this.data;
      this.at = i;
      const where = this.position(i);
      this.$root.classList.add("is-hover");
      if (this.$refs.cross) {
        this.$refs.cross.setAttribute("x1", where * VIEW_W);
        this.$refs.cross.setAttribute("x2", where * VIEW_W);
      }
      if (this.$refs.band) this.$refs.band.setAttribute("x", (i / this.count()) * VIEW_W);
      this.$root.querySelectorAll("[data-dot]").forEach((dot) => {
        const y = data.series[Number(dot.dataset.dot)]?.y[i];
        dot.classList.toggle("is-on", y !== null && y !== undefined);
        if (y === null || y === undefined) return;
        dot.setAttribute("cx", `${where * 100}%`);
        dot.setAttribute("cy", `${(y / this.plotHeight()) * 100}%`);
      });
      this.tooltip(i, where);
      if (announce && this.$refs.live) {
        const parts = data.series.map((s) => `${s.name} ${s.v[i]}`);
        if (data.total) parts.push(`${data.totalLabel} ${data.total[i]}`);
        this.$refs.live.textContent = `${data.x[i]}: ${parts.join(", ")}`;
      }
    },
    tooltip(i, where) {
      const tip = this.$refs.tip;
      if (!tip) return;
      const data = this.data;
      const head = document.createElement("div");
      head.className = "el-chart-tip-head";
      head.textContent = data.x[i];
      const rows = data.series.map((s) => row(s.color, s.name, s.v[i], s.dashed ? "is-dashed" : ""));
      if (data.total) rows.push(row("", data.totalLabel, data.total[i], "is-total"));
      tip.replaceChildren(head, ...rows);
      tip.style.left = `${where * 100}%`;
      tip.classList.toggle("is-flip", where > 0.6);
    },
  };
}
