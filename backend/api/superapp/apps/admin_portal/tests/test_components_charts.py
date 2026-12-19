"""The dashboard charts (components/charts/): round ticks, value formats, escaping, gaps, every chart rendering, and
the metric card's change with its sign and colour."""

import datetime as dt
import json
import re
from decimal import Decimal
from html import unescape

from django.template import Context, Template
from django.test import SimpleTestCase, override_settings
from django.utils import translation

from ..components.charts import (
    AreaChart,
    BarChart,
    ChartPlaceholder,
    ChartSkeleton,
    DonutChart,
    Format,
    LineChart,
    MeterChart,
    MetricCard,
    Series,
    Sparkline,
)
from ..components.charts.metric_card import change, delta_text, delta_tone
from ..components.charts.scale import area_path, bar_path, label_indexes, line_path, nice_ticks, point_x, segments

DAY = dt.date(2026, 1, 1)


def days(*values):
    return [(DAY + dt.timedelta(days=i), value) for i, value in enumerate(values)]


def data_of(html):
    return json.loads(unescape(re.search(r'data-chart="([^"]*)"', html).group(1)))


class TickTests(SimpleTestCase):
    def test_round_steps_from_zero(self):
        self.assertEqual(nice_ticks(0, 1430), [0, 500, 1000, 1500])
        self.assertEqual(nice_ticks(0, 98), [0, 25, 50, 75, 100])
        self.assertEqual(nice_ticks(0, 0.7), [0, 0.2, 0.4, 0.6, 0.8])

    def test_zero_is_always_in(self):
        self.assertEqual(nice_ticks(400, 900)[0], 0)
        self.assertEqual(nice_ticks(-500, -20)[-1], 0)
        self.assertIn(0, nice_ticks(-3, 7))

    def test_flat_or_empty_data_still_has_a_scale(self):
        self.assertEqual(nice_ticks(0, 0), [0, 0.25, 0.5, 0.75, 1])
        self.assertEqual(len(nice_ticks(5, 5)), len(set(nice_ticks(5, 5))))

    def test_no_float_noise(self):
        for tick in nice_ticks(0, 0.3):
            self.assertEqual(tick, round(tick, 6))

    def test_points_are_spread_and_labels_thinned(self):
        self.assertEqual([point_x(i, 3) for i in range(3)], [0, 500, 1000])
        self.assertEqual(point_x(0, 1), 500)
        self.assertEqual(label_indexes(4), [0, 1, 2, 3])
        indexes = label_indexes(28)
        self.assertEqual((indexes[0], indexes[-1]), (0, 27))
        self.assertLessEqual(len(indexes), 6)


class FormatTests(SimpleTestCase):
    def test_currency(self):
        with translation.override("en"):
            self.assertEqual(Format.currency("EUR")(1240.5), "€1,240.50")
            self.assertEqual(Format.currency("EUR")(Decimal("-12480.5")), "−€12,480.50")
            self.assertEqual(Format.currency("USD").short(1500), "$1.5K")
            self.assertEqual(Format.currency("EUR", show_code=True)(24), "€24.00 EUR")
            self.assertEqual(Format.currency("JPY")(1240), "¥1,240")
            self.assertEqual(Format.currency("CHF")(5), "CHF 5.00")

    def test_german_writes_the_symbol_after(self):
        with translation.override("de"):
            self.assertEqual(Format.currency("EUR")(Decimal("1240.5")), "1.240,50 €")
            self.assertEqual(Format.percent()(12.5), "12,5 %")

    def test_numbers_percent_and_compact(self):
        with translation.override("en"):
            self.assertEqual(Format.number()(1240.4), "1,240")
            self.assertEqual(Format.number(2)(Decimal("0.125")), "0.13")  # half up, not to even
            self.assertEqual(Format.percent()(12.345), "12.3%")
            self.assertEqual(Format.percent(fraction=True)(0.125), "12.5%")
            self.assertEqual(Format.compact()(12_400_000), "12.4M")
            self.assertEqual(Format.compact()(1000), "1K")
            self.assertEqual(Format.compact()(999_960), "1M")
            self.assertEqual(Format.number().short(950), "950")
            self.assertEqual(Format.number().short(2.5), "2.5")

    def test_missing_values(self):
        self.assertEqual(Format.currency("EUR")(None), "—")
        self.assertEqual(Format.number().short(None), "—")


class GapTests(SimpleTestCase):
    def test_a_gap_splits_the_line(self):
        points = [(0, 10), (500, None), (1000, 4)]
        self.assertEqual(segments(points), [[(0, 10)], [(1000, 4)]])
        self.assertEqual(line_path([(0, 10), (250, 8), (500, None), (750, 6), (1000, 4)]), "M0 10L250 8M750 6L1000 4")
        self.assertEqual(line_path(points), "M0 10h0M1000 4h0")  # a lone point is a dot

    def test_area_closes_each_piece_on_the_base(self):
        self.assertEqual(area_path([(0, 10), (500, 5), (1000, None)], 20), "M0 20L0 10L500 5L500 20Z")

    def test_bars(self):
        self.assertTrue(bar_path(0, 10, 5, 50).startswith("M0 50V7Q"))
        self.assertEqual(bar_path(0, 10, 50, 50), "")

    def test_gaps_reach_the_tooltip_as_missing(self):
        html = str(LineChart(series=[Series("Payments", days(3, None, 5))]))
        data = data_of(html)
        self.assertIsNone(data["series"][0]["y"][1])
        self.assertEqual(data["series"][0]["v"][1], "—")
        self.assertIn("M", html)

    def test_non_numbers_are_gaps(self):
        self.assertEqual(Series("x", days(1, "n/a", float("nan"), True)).ys, [1, None, None, None])


class EscapingTests(SimpleTestCase):
    NAME = '<script>alert("x")</script>'

    def test_series_names_and_titles_are_escaped(self):
        charts = [
            LineChart(series=[Series(self.NAME, days(1, 2, 3))], title=self.NAME),
            AreaChart(series=[Series(self.NAME, days(1, 2, 3))]),
            BarChart(categories=[self.NAME, "b"], series=[Series(self.NAME, [(self.NAME, 1), ("b", 2)])]),
            MeterChart(segments=[(self.NAME, 3)]),
            DonutChart(segments=[(self.NAME, 3)], center_label=self.NAME),
            MetricCard(self.NAME, 3, info=self.NAME, href='"><script>'),
            Sparkline(values=[1, 2], label=self.NAME),
        ]
        for chart in charts:
            with self.subTest(type(chart).__name__):
                html = str(chart)
                self.assertNotIn("<script", html)
                self.assertIn("&lt;script&gt;", html)

    def test_the_data_attribute_round_trips(self):
        data = data_of(str(LineChart(series=[Series(self.NAME, days(1, 2))])))
        self.assertEqual(data["series"][0]["name"], self.NAME)

    def test_unknown_colours_are_refused(self):
        with self.assertRaises(ValueError):
            Series("x", [], color="#ff0000")
        with self.assertRaises(ValueError):
            Sparkline(values=[1], color="red")


class RenderTests(SimpleTestCase):
    def test_every_chart_renders(self):
        charts = [
            LineChart(series=[Series("A", days(1, 4, 2)), Series("B", days(2, 3, 1), "chart-compare", dashed=True)], live=True),
            AreaChart(series=[Series("A", days(Decimal("1.5"), Decimal("2.25")))], y_format=Format.currency("EUR")),
            BarChart(categories=["a", "b"], series=[Series("A", [("a", 1), ("b", 2)]), Series("B", [("a", 3), ("b", -1)], "chart-2")]),
            BarChart(categories=["a", "b"], series=[Series("A", [("a", 1), ("b", 2)])], stacked=False),
            Sparkline(values=[1, None, 3]),
            MeterChart(segments=[("a", 1), ("b", 2, "chart-4")]),
            DonutChart(segments=[(str(i), i + 1) for i in range(8)]),
            MetricCard("Volume", 10, previous=8, chart=Sparkline(values=[1, 2])),
            ChartSkeleton(120),
        ]
        for chart in charts:
            with self.subTest(type(chart).__name__):
                html = str(chart)
                self.assertTrue(html.strip())
                self.assertNotIn("<script", html)
                self.assertNotIn(" style=", html)
                self.assertNotRegex(html, r"#[0-9a-fA-F]{6}\b")

    def test_template_tag_and_variable_agree_on_markup(self):
        chart = MeterChart(segments=[("a", 1)])
        tag = Template("{% load ui_charts %}{% chart chart %}").render(Context({"chart": chart}))
        variable = Template("{{ chart }}").render(Context({"chart": chart}))
        self.assertEqual(tag.count("el-meter-seg"), variable.count("el-meter-seg"))
        self.assertIn("el-chart-skel", Template("{% load ui_charts %}{% chart_skeleton 90 %}").render(Context()))

    def test_coordinates_are_never_localised(self):
        with translation.override("de"), override_settings(USE_THOUSAND_SEPARATOR=True):
            html = str(LineChart(series=[Series("A", days(1.5, 2500, 3))], y_format=Format.currency("EUR")))
        for value in re.findall(r' (?:d|y1|cy|height|viewBox)="([^"]*)"', html):
            self.assertNotIn(",", value)

    def test_empty_keeps_the_height(self):
        html = str(LineChart(series=[Series("A", [])], height=220))
        self.assertIn("No data for this period.", html)
        self.assertIn('height="220"', html)
        self.assertNotIn("x-data", html)
        self.assertIn('height="200"', str(BarChart(categories=[], series=[], height=200)))
        self.assertIn('height="140"', str(ChartSkeleton(140)))

    def test_the_drawn_chart_is_its_height(self):
        html = str(LineChart(series=[Series("A", days(1, 2))], height=180))
        self.assertIn('height="156"', html)  # the plot; the x labels' row (24 px) makes 180

    def test_y_labels_and_a_screen_reader_table(self):
        html = str(LineChart(series=[Series("Volume", days(100, 1400))], y_format=Format.currency("USD")))
        self.assertIn("$1.5K", html)
        self.assertIn("<table>", html)
        self.assertIn('aria-label="Line chart of Volume: 2 points', html)

    def test_comparison_series_is_dashed_and_under(self):
        html = str(LineChart(series=[Series("Now", days(1, 2)), Series("Before", days(2, 1), "chart-compare", dashed=True)]))
        self.assertLess(html.index("is-dashed"), html.index("el-chart-line el-c-chart-1"))

    def test_stacked_totals(self):
        chart = BarChart(categories=["a"], series=[Series("A", [("a", 2)]), Series("B", [("a", 3)], "chart-2")])
        data = data_of(str(chart))
        self.assertEqual(data["total"], ["5"])

    def test_chosen_x_labels_show_at_every_width_with_their_own_text(self):
        hours = [f"{hour:02d}:00" for hour in range(24)]
        series = [Series("A", [(hour, 1) for hour in hours])]
        chart = BarChart(categories=hours, series=series, x_ticks={0: "00", 12: "12", 23: "23"})
        labels = chart.get_context()["x_labels"]
        shown = [(label["text"], label["middle"]) for label in labels]
        self.assertEqual(shown, [("00", False), ("12", False), ("23", False)])  # never hidden when narrow
        # The first and last start and end at the plot's edges, inside it.
        placed = [(label["pct"], label["anchor"]) for label in labels]
        self.assertEqual(placed, [("0", "start"), ("52.084", "middle"), ("100", "end")])
        self.assertEqual(data_of(str(chart))["x"][12], "12:00")  # the tooltip keeps the category's name
        self.assertEqual(len(BarChart(categories=hours, series=series, x_ticks=(0, 6)).get_context()["x_labels"]), 2)

    def test_donut_folds_small_slices(self):
        rows = DonutChart(segments=[(str(i), 10 - i) for i in range(7)]).get_context()["rows"]
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[-1]["label"], "Other")


class MetricCardTests(SimpleTestCase):
    def test_change_from_the_previous_period(self):
        self.assertAlmostEqual(change(110, 100), 10.0)
        self.assertAlmostEqual(change(Decimal("90"), Decimal("100")), -10.0)
        self.assertIsNone(change(5, 0))
        self.assertIsNone(change(5, None))

    def test_sign_and_colour(self):
        with translation.override("en"):
            self.assertEqual(delta_text(2.4512), "+2.45%")
            self.assertEqual(delta_text(-0.34), "−0.34%")
            self.assertEqual(delta_text(0.001), "0.00%")
        self.assertEqual(delta_tone(2.0), "ok")
        self.assertEqual(delta_tone(-2.0), "bad")
        self.assertEqual(delta_tone(0.0), "neutral")
        self.assertEqual(delta_tone(2.0, invert=True), "bad")

    def test_card_renders_its_parts(self):
        with translation.override("en"):
            html = str(MetricCard("Volume", Decimal("110"), Format.currency("EUR"), previous=Decimal("100"),
                                  href="/x/", updated="today", selected=True))  # fmt: skip
        self.assertIn("€110.00", html)
        self.assertIn("+10.00%", html)
        self.assertIn("is-ok", html)
        self.assertIn("€100.00 previous period", html)
        self.assertIn("is-selected", html)
        self.assertIn('href="/x/"', html)
        self.assertIn("Updated today", html)

    def test_from_nothing_the_change_is_infinite(self):
        html = str(MetricCard("New customers", 2, previous=0))
        self.assertIn("+∞", html)
        self.assertIn("el-mcard-delta is-ok", html)
        self.assertIn("−∞", str(MetricCard("Net volume", -5, previous=0)))
        self.assertNotIn("el-mcard-delta", str(MetricCard("Nothing", 0, previous=0)))
        self.assertIn("is-bad", str(MetricCard("Refunds", 3, previous=0, invert=True)))

    def test_the_value_with_the_previous_period_beside_it_then_view_more_and_updated(self):
        with translation.override("en"):
            html = str(MetricCard("Volume", 110, Format.currency("EUR"), previous=100, href="/x/", updated="today"))
        figures = html.split('class="el-mcard-figures"')[1].split("</div>")[0]
        self.assertIn("€100.00 previous period", figures)
        foot = html.split('class="el-mcard-foot"')[1]
        self.assertLess(foot.index("View more"), foot.index("Updated today"))

    def test_a_line_with_its_ends_labelled(self):
        chart = LineChart(series=[Series("Volume", [(i, v) for i, v in enumerate([0, 5, 2])])], y_axis="ends")
        html = str(chart)
        self.assertIn("el-chart-body is-ends", html)
        self.assertIn('<span class="el-chart-yend is-top" aria-hidden="true">', html)
        self.assertIn('<span class="el-chart-yend is-bottom" aria-hidden="true">0</span>', html)
        self.assertNotIn("el-chart-gridline", html)
        self.assertNotIn('class="el-chart-y"', html)

    def test_given_delta_wins_and_down_can_be_good(self):
        html = str(MetricCard("Refunds", 5, delta=-3, invert=True))
        self.assertIn("−3.00%", html)
        self.assertIn("is-ok", html)


class ChartPlaceholderTests(SimpleTestCase):
    """An empty chart's stand-in: its kind's shape in greys, the same each time, hidden, no style= (the CSP)."""

    def test_every_kind_draws_its_shape_hidden_and_the_same_each_time(self):
        shapes = {"line": "el-ph-line", "area": "el-ph-fill", "bar": "el-ph-shape", "meter": "is-meter",
                  "donut": "el-ph-ring", "metric": "is-value", "list": "el-ph-lines"}  # fmt: skip
        for kind, shape in shapes.items():
            with self.subTest(kind=kind):
                html = str(ChartPlaceholder(kind))
                self.assertTrue(html.startswith(f'<div class="el-chart-ph is-{kind}" aria-hidden="true">'))
                self.assertIn(shape, html)
                self.assertEqual(html, str(ChartPlaceholder(kind)))
                self.assertNotIn("style=", html)
                self.assertNotRegex(html, r"chart-\d|fill-primary")  # no data colour
        self.assertEqual(str(ChartPlaceholder("pie")), str(ChartPlaceholder("line")))

    def test_its_numbers_are_not_localized(self):
        with translation.override("ro"):
            html = str(ChartPlaceholder("bar"))
        self.assertEqual(html.count("<rect "), 12)
        self.assertIn('x="8.58" y="28.8" width="5.58" height="31.2"', html)
