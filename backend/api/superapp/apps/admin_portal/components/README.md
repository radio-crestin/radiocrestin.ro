# Components

The theme's Python components, form inputs and charts, one row each with an example. Open it to pick an input or a
chart for a page; how they look and when to use which is in `themes/dashboard/DESIGN_SYSTEM.md` §11 and §12.

Each draws itself through a template in `themes/base/templates/components/` on the active theme's tokens, works without
JavaScript, in htmx-swapped fragments and under the strict CSP; the gallery (`/<admin>/ui/gallery/`) shows them all.
Template components (buttons, badges, banners, menus, …) are in `themes/base/templates/ui/components/`.

## Inputs

```python
from superapp.apps.admin_portal.components.inputs import CurrencyAmountField, DateRangeField, SelectInput
```

Every widget works with no arguments. Labels, help text and errors come from the Django field: render a field with
`{% include "components/inputs/field.html" with field=form.amount %}` (label, "Optional", the error with its icon or
the help text) or with your own markup around `{{ field }}`.

| Class | What it is | Example |
|---|---|---|
| `AffixInput` | text with a fixed prefix, suffix or leading icon | `forms.CharField(widget=AffixInput(prefix="https://", suffix=".com"))` |
| `SearchInput` | search field: magnifier, clear button, `/` focuses it | `forms.CharField(required=False, widget=SearchInput(shortcut="/"))` |
| `CurrencyInput` | an amount in one currency: symbol before, code after, right-aligned tabular | `forms.DecimalField(decimal_places=2, widget=CurrencyInput(currency="EUR"))` |
| `CurrencyAmountWidget` | amount + currency select in one box (the widget of `CurrencyAmountField`) | `CurrencyAmountWidget(currencies=("EUR", "USD"))` |
| `CurrencyAmountField` | cleans to `Money(amount: Decimal, currency: str)`, a named tuple | `budget = CurrencyAmountField(currencies=("EUR", "USD", "GBP"))` |
| `PercentInput` | a number with a "%" suffix | `forms.DecimalField(widget=PercentInput())` |
| `DateInput` | the native date picker in the theme's box, ISO value | `forms.DateField(widget=DateInput())` |
| `DateRangeWidget` | start and end dates plus a presets menu (Today … All time) | `DateRangeWidget(presets=("today", "last_7_days", "month_to_date"))` |
| `DateRangeField` | cleans to `(start, end)` dates, or `None` when both are empty | `period = DateRangeField(required=False)` |
| `DateRangePickerField` | Stripe's date range control: a chip "Date range \| Last 7 days ▾", a popover with periods, Start / End, two months, Clear / Apply; cleans to `(start, end)` or `None` (widget `DateRangePickerWidget`) | `period = DateRangePickerField(required=False, names=("after", "before"), presets=("today", "last_7_days", "month_to_date"))` |
| `date_range_picker()` | the same control outside a form (a toolbar, a GET form): two fields with your names, ISO dates in the query string; `read_range(request.GET, "start", "end")` reads them back | in the view `picker = date_range_picker("start", "end", *read_range(request.GET, "start", "end"), submit=True)`, in the template `{% include "components/inputs/date_range_picker.html" with picker=picker %}` |
| `SelectInput` | a select: native for short lists, the searchable selector from 12 options (`search=True/False` decides) | `forms.ChoiceField(choices=COUNTRIES, widget=SelectInput())` |
| `ComboSelect` | the theme's searchable selector, always (`ui.widgets.Combo`) | `forms.ModelChoiceField(queryset=Customer.objects.all(), widget=ComboSelect())` |
| `ComboSelectMultiple` | the searchable selector for several values; the list stays open while you tick | `forms.ModelMultipleChoiceField(queryset=Tag.objects.all(), widget=ComboSelectMultiple())` |
| `SwitchInput` | an on/off switch (`role="switch"`) for settings that apply at once | `forms.BooleanField(required=False, widget=SwitchInput(text=_("Email receipts")))` |
| `CheckboxInput` | a checkbox with its text beside it | `forms.BooleanField(widget=CheckboxInput(text=_("I agree to the terms")))` |
| `RadioCards` | one choice as cards: title, description, icon, an amount at the right (`asides`) | `forms.ChoiceField(choices=PLANS, widget=RadioCards(descriptions={"pro": _("For teams")}, icons={"pro": "users"}, asides={"pro": "€29"}))` |
| `CheckboxCards` | several choices as cards | `forms.MultipleChoiceField(choices=EVENTS, widget=CheckboxCards(descriptions=EVENT_TEXTS))` |
| `SegmentedControl` | one choice of a few, as a segmented control with a sliding thumb | `forms.ChoiceField(choices=INTERVALS, widget=SegmentedControl())` |
| `TagsInput` | free tags as chips, with suggestions (the widget of `TagsField`) | `TagsInput(suggestions=("vip", "urgent"))` |
| `TagsField` | cleans to a list of unique tags | `labels = TagsField(required=False, suggestions=("vip", "urgent"), max_tags=10)` |
| `ColorInput` | colour swatches plus a #RRGGBB field | `ColorInput()` (swatches: `themes.colors.PRESETS`) |
| `ColorField` | validates and cleans to `#RRGGBB` upper case | `accent = ColorField(required=False)` |
| `OTPInput` | a one-time code as boxes; a paste fills them all | `forms.CharField(min_length=6, max_length=6, widget=OTPInput(length=6))` |
| `FileDropInput` | a dashed drop zone, the chosen files with sizes and upload progress | `forms.FileField(widget=FileDropInput(attrs={"accept": ".pdf"}))` |
| `AutoTextarea` | a textarea that grows with its text, with a counter against the field's `max_length` | `forms.CharField(max_length=500, widget=AutoTextarea())` |

## Charts

```python
from superapp.apps.admin_portal.components.charts import AreaChart, Format, MetricCard, Series
```

A chart is a dataclass: put it in the context and write `{{ chart }}`, or `{% load ui_charts %}{% chart obj %}`.
Python works out the scale (round ticks that include 0), the labels ("€1.5K") and the screen-reader summary and table;
one Alpine component (`elChart`) adds the crosshair, the tooltip and the keyboard. Colours are `chart-1` … `chart-6`
and `chart-compare` (CSS classes on the theme's tokens), never hex. No data draws "No data for this period." at the
same height.

| Class | What it is | Example |
|---|---|---|
| `Series` | one named line or set of bars: `(x, y)` points, a colour, dashed for the previous period | `Series(_("Net volume"), points, color="chart-1")` |
| `Format` | how values read: `currency(code)`, `number(decimals)`, `percent(decimals, fraction=False)`, `compact()` | `Format.currency("EUR")` |
| `LineChart` | lines over time, y labels on the right (`y_axis="left"`, or `"ends"`: the highest and lowest only, at the left, as a metric card draws them), a dashed comparison | `LineChart([this, Series(_("Previous"), prev, color="chart-compare", dashed=True)], y_format=Format.currency("EUR"))` |
| `AreaChart` | a line chart with the fill fading below | `AreaChart([Series(_("Gross volume"), points)], height=180)` |
| `BarChart` | stacked or grouped bars per category | `BarChart(categories=months, series=[paid, refunded], stacked=True)` |
| `Sparkline` | a small line with no axes, for cards and table cells | `Sparkline(values=[3, 5, 4, 8], color="chart-2")` |
| `MeterChart` | one bar of parts with a legend of values and shares (`rows=True`: a breakdown, a row per part with its value on the right) | `MeterChart(segments=[(_("Card"), 820), (_("SEPA"), 310, "chart-2")])` |
| `DonutChart` | a ring of at most 5 parts (the rest is "Other"), the total in the middle | `DonutChart(segments=by_country, center_label=_("Customers"))` |
| `MetricCard` | a KPI: title with (i) and the change as a badge ("+∞" from zero), the value with the previous period beside it, a chart, "View more" and "Updated" | `MetricCard(title=_("Net volume"), value=12480, previous=11020, value_format=Format.currency("EUR"), chart=AreaChart([...]))` |
| `ChartPlaceholder` | an empty chart's stand-in: its kind's shape in grey, aria-hidden (a widget with no data, under its words) | `ChartPlaceholder("bar")` |
| `ChartSkeleton` | the loading shape at the chart's height (`{% chart_skeleton 180 %}`) | `ChartSkeleton(height=180)` |
| `ChartPlaceholder` | an empty chart's stand-in: its kind's shape in grey, aria-hidden (a widget with no data) | `ChartPlaceholder("bar")` |
