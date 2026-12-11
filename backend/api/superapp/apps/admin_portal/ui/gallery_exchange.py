"""The component gallery's import and export dialogs (ui/gallery.py): the real templates and forms with sample
invoices. Nothing is stored or imported; the export downloads the sample rows."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import tablib
from django.contrib import messages
from django.http import HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from import_export import fields, resources
from import_export.forms import ConfirmImportForm

from superapp.apps.admin_portal.ui import list_export
from superapp.apps.admin_portal.ui.containers import container_of
from superapp.apps.admin_portal.ui.data_exchange import ImportColumn, LabelledExportForm, LimitedImportForm
from superapp.apps.admin_portal.ui.exchange_formats import FORMATS, CsvFormat, max_bytes, max_rows, megabytes
from superapp.apps.admin_portal.ui.pages import PageHeader

if TYPE_CHECKING:
    from django.http import HttpRequest

PARTS = frozenset({"import", "export", "import-confirm"})
SAMPLE_ROWS = [
    ("INV-2026-0042", "Acme GmbH", "paid", "1240.00", "2026-10-12"),
    ("INV-2026-0043", "Nordlicht KG", "overdue", "312.50", "2026-09-03"),
    ("INV-2026-0044", "Havel & Söhne", "draft", "89.90", "2026-10-15"),
]
SAMPLE_IMPORT_COLUMNS = [
    ImportColumn("number", gettext_lazy("Invoice"), False, "", gettext_lazy("Empty for a new invoice.")),
    ImportColumn("customer", gettext_lazy("Customer"), True, "C-10992", gettext_lazy("The customer number.")),
    ImportColumn("status", gettext_lazy("Status"), True, "draft", gettext_lazy("One of: draft, paid, overdue.")),
    ImportColumn("total", gettext_lazy("Total"), True, "19.99", gettext_lazy("A number with a decimal point.")),
    ImportColumn("issued", gettext_lazy("Issued"), False, "2026-01-31", gettext_lazy("Date: YYYY-MM-DD.")),
]


class SampleInvoiceResource(resources.Resource):
    """Invoices as a resource without a model: what the forms list."""

    number = fields.Field(attribute="number", column_name="number")
    customer = fields.Field(attribute="customer", column_name="customer")
    status = fields.Field(attribute="status", column_name="status")
    total = fields.Field(attribute="total", column_name="total")
    issued = fields.Field(attribute="issued", column_name="issued")
    site = fields.Field(attribute="site", column_name="site")

    @classmethod
    def get_display_name(cls) -> str:
        return str(_("Invoices"))


def _exchange(here: str, dialog: bool) -> dict[str, Any]:
    return {
        "dialog": dialog,
        "list_url": f"{here}#g-exchange",
        "things": _("invoices"),
        "import_url": f"{here}?part=import",
        "confirm_url": f"{here}?part=import-confirm",
        "max_rows": max_rows(),
        "max_mb": megabytes(max_bytes()),
        "columns": SAMPLE_IMPORT_COLUMNS,
        "templates": [],
        "accept": ".csv,.json,.xlsx,.yaml,.yml",
    }


def _preview() -> SimpleNamespace:
    def changed(old: str, new: str) -> Any:
        return format_html("<del>{}</del><ins>{}</ins>", old, new)

    rows = [
        SimpleNamespace(import_type="new", diff=["", "C-20417", "draft", "640.00", "2026-10-20"]),
        SimpleNamespace(import_type="new", diff=["", "C-10992", "draft", "75.00", "2026-10-21"]),
        SimpleNamespace(
            import_type="update", diff=["INV-2026-0043", "C-31877", changed("overdue", "paid"), "312.50", "2026-09-03"]
        ),
        SimpleNamespace(import_type="skip", diff=["INV-2026-0042", "C-10992", "paid", "1240.00", "2026-10-12"]),
    ]
    return SimpleNamespace(
        totals={"new": 2, "update": 1, "skip": 1, "delete": 0},
        diff_headers=[str(column.label) for column in SAMPLE_IMPORT_COLUMNS],
        valid_rows=rows,
    )


def respond(request: HttpRequest, part: str) -> HttpResponse:
    """The gallery's ?part=import / import-confirm / export, GET and POST."""
    here = reverse("admin:ui_gallery")
    htmx = getattr(request, "htmx", None)
    dialog = bool(getattr(htmx, "request", False) and getattr(htmx, "target", None) == "modal-content")
    resources_ = [SampleInvoiceResource]
    formats = [format_class for format_class in FORMATS if format_class.is_available()]
    if part == "import-confirm":
        messages.success(request, _("Sample only: nothing was imported."))
        if container_of(request):
            from superapp.apps.admin_portal.ui.containers import go  # noqa: PLC0415

            return go(f"{here}#g-exchange")
        return HttpResponseRedirect(f"{here}#g-exchange")
    if part == "export":
        form = LabelledExportForm(formats, resources_, data=request.POST or None)
        if request.method == "POST":
            headers = ["number", "customer", "status", "total", "issued", "site"]
            data = tablib.Dataset(*[(*row, "BER1") for row in SAMPLE_ROWS], headers=headers)
            response = HttpResponse(CsvFormat().export_data(data), content_type="text/csv")
            response["Content-Disposition"] = 'attachment; filename="sample-invoices.csv"'
            return response
        for name, field in form.fields.items():  # the list's columns ticked, the site not
            if getattr(field, "is_selectable_field", False):
                field.initial = not name.endswith("_site")
        boxes = [bound for bound in form if getattr(bound.field, "is_selectable_field", False)]
        context = {
            "form": form,
            "ui_page": PageHeader(title=_("Export invoices")),
            "ui_exchange": {
                **_exchange(here, dialog),
                "count": len(SAMPLE_ROWS),
                "scope": _("Exports the 3 rows of this view, with its search and filters."),
                "ranges": list_export.range_choices(request),
                "date_label": _("Issued"),
                "picker": list_export.custom_picker(request),
                "groups": [
                    list_export.ColumnGroup(_("Invoice"), [b for b in boxes if not b.name.endswith("_site")]),
                    list_export.ColumnGroup(_("Other"), [b for b in boxes if b.name.endswith("_site")]),
                ],
                "default_count": len(boxes) - 1,
                "all_count": len(boxes),
                "zones": list_export.zone_choices(request),
                "columns_default": ", ".join(str(b.label) for b in boxes if not b.name.endswith("_site")),
                "columns_all": ", ".join(str(b.label) for b in boxes),
            },
        }
        if container_of(request):
            return TemplateResponse(request, "ui/admin/export_container.html", context)
        return TemplateResponse(request, "ui/admin/export_form.html", context)
    form = LimitedImportForm(formats, resources_, data=request.POST or None, files=request.FILES or None)
    context: dict[str, Any] = {
        "form": form,
        "ui_page": PageHeader(title=_("Import invoices")),
        "ui_exchange": _exchange(here, dialog),
        "dialog": True,
    }
    if request.method == "POST":  # any file: the sample preview
        context["result"] = _preview()
        context["confirm_form"] = ConfirmImportForm(
            initial={"import_file_name": "sample", "original_file_name": "invoices.csv", "format": "0"}
        )
        context["ui_left_out"] = [
            SimpleNamespace(
                number=5, field_specific_errors={_("Total"): [_("Enter a number.")]}, non_field_specific_errors=[]
            )
        ]
    if container_of(request):
        return TemplateResponse(request, "ui/admin/import_container.html", context)
    return TemplateResponse(request, "ui/admin/import_body.html", context)
