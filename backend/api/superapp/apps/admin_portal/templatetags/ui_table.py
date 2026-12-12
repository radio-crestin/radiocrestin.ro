"""The theme's data table tags (`{% load ui_table %}`, themes/dashboard/DESIGN_SYSTEM.md §10).

- `{% ui_table_row_menu cl instance as items %}`: a row's "…" menu on Unfold's own list (ui/table.py row_menu);
  the theme's list builds its rows in Python (UIChangeList.ui_table).
"""

from __future__ import annotations

from typing import Any

from django import template

from superapp.apps.admin_portal.ui.table import row_menu

register = template.Library()


@register.simple_tag(takes_context=True)
def ui_table_row_menu(context: Any, cl: Any, instance: Any) -> list[Any]:
    # The result list's own context has no request: the change list keeps it.
    request = getattr(cl, "request", None) or context.get("request")
    return row_menu(cl, request, instance)


@register.filter
def ui_rail_value(field: Any) -> Any:
    """A field's value in the summary rail (ui/admin/fieldset_module.html with `rail`): dates as table cells
    show them (ui.table.short_date: "10 Dec, 23:59"), anything else as the main column shows it."""
    import datetime as dt  # noqa: PLC0415

    from superapp.apps.admin_portal.templatetags.ui import ui_value  # noqa: PLC0415
    from superapp.apps.admin_portal.ui.table import short_date  # noqa: PLC0415

    readonly = getattr(field, "is_readonly", False)
    name = field.field["name"] if readonly else field.field.name
    form = field.form if readonly else field.field.form
    value = getattr(form.instance, name, None) if isinstance(name, str) else None
    if isinstance(value, dt.date):
        return short_date(value)
    return field.contents() if readonly else ui_value(field.field)


@register.simple_tag
def ui_table_samples() -> dict[str, Any]:
    """Sample data for the gallery's "Data tables" section (ui/gallery/sections/data.html): view tabs, pills, a
    table of each column kind, a pager and a property list, drawn by the same templates as a list page."""
    import datetime as dt  # noqa: PLC0415
    from types import SimpleNamespace  # noqa: PLC0415

    from django.utils import timezone  # noqa: PLC0415
    from django.utils.html import format_html  # noqa: PLC0415
    from django.utils.translation import gettext as _  # noqa: PLC0415
    from unfold.utils import display_for_label  # noqa: PLC0415

    from superapp.apps.admin_portal.ui.pages import Action, DetailRow, MenuItem  # noqa: PLC0415
    from superapp.apps.admin_portal.ui.table import Cell, Column, Row, Table, copy_id_item, short_date  # noqa: PLC0415

    now = timezone.now()
    tones = {"paid": "success", "failed": "danger", "pending": "info"}
    payments = [
        ("€24.00", "paid", _("Pro plan, monthly"), "jane.diaz@example.com", now - dt.timedelta(hours=3)),
        ("€1,280.50", "pending", _("Invoice 2026-0042"), "omar.haddad@example.com", now - dt.timedelta(days=2)),
        ("€9.99", "failed", _("Seat upgrade"), "li.wei@example.com", now - dt.timedelta(days=400)),
    ]
    columns = [
        Column("amount", _("Amount"), "key", role="key", sortable=True, sorted=True, url_sort="#"),
        Column("status", _("Status"), "status", role="status"),
        Column("description", _("Description"), "text", role="fact"),
        Column("customer", _("Customer"), "text", role="fact"),
        Column("created", _("Created"), "date", sortable=True, url_sort="#"),
    ]
    rows = []
    for index, (amount, status, description, email, when) in enumerate(payments, start=1):
        label = display_for_label((status, _(status.capitalize())), "-", tones)
        cells = [
            Cell(format_html('<a class="el-dt-link" href="#" data-row-link>{}</a>', amount), "key", "amount", "key", tag="th"),
            Cell(label, "status", "status", "status"),
            Cell(description, "text", "description", "fact", title=description),
            Cell(email, "text", "customer", "fact", title=email),
            Cell(short_date(when), "date", "created"),
        ]
        menu = [MenuItem(_("Open"), href="#", icon="arrow"), MenuItem(separator=True), copy_id_item(f"pay_{index:04d}"),
                MenuItem(_("History"), href="#", icon="history"), MenuItem(separator=True),
                MenuItem(_("Delete"), href="#", icon="trash", danger=True)]  # fmt: skip
        rows.append(Row(pk=index, url="#", cells=cells, menu=menu, label=amount))
    pager = {"start": 1, "end": 20, "total": 844, "previous": "", "next": "#"}
    return {
        "views": [
            {"label": _("All"), "count": 844, "href": "#", "current": True},
            {"label": _("Paid"), "count": 1204, "href": "#", "current": False},
            {"label": _("Failed"), "count": 12, "href": "#", "current": False},
            {"label": _("Pending"), "count": 3, "href": "#", "current": False},
        ],
        "pills": [{"title": _("Status"), "value": _("Paid")}, {"title": _("Created"), "value": _("Last 7 days")}],
        "table": Table(columns=columns, rows=rows),
        "cl": SimpleNamespace(ui_pager=pager, model_admin=SimpleNamespace(ui_row_link=False), ui_filtered=False,
                              ui_clear_filters="#", opts=SimpleNamespace(verbose_name_plural=_("payments"))),
        "filtered": SimpleNamespace(ui_filtered=True, ui_clear_filters="#", query="jane"),
        "empty_page": SimpleNamespace(primary=Action(_("Add payment"), href="#", icon="plus", variant="primary", kbd="N")),
        "rail": [
            DetailRow(_("ID"), "pay_0001", mono=True, copy=True),
            DetailRow(_("Customer"), "jane.diaz@example.com", href="#"),
            DetailRow(_("Created"), short_date(now - dt.timedelta(hours=3))),
            DetailRow(_("Payment method"), "Visa •••• 4242"),
            DetailRow(_("Statement descriptor"), "ACME"),
            DetailRow(_("Risk"), _("Normal")),
            DetailRow(_("Refunded"), _("No")),
        ],
    }
