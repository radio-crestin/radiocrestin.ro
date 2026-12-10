"""The component gallery (<admin>/ui/gallery/): every theme component in one
page, light and dark, English and German, as a review aid and a reference for
whoever builds pages. Shows sample data only."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any, ClassVar

from django import forms
from django.contrib import messages
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from superapp.apps.admin_portal.ui import diffs, gallery_exchange
from superapp.apps.admin_portal.ui.admin import confirm_dialog
from superapp.apps.admin_portal.ui.columns import COLUMNS_FIELD
from superapp.apps.admin_portal.ui.icons import PATHS
from superapp.apps.admin_portal.ui.pages import (
    Action,
    Choice,
    Crumb,
    DetailRow,
    MenuItem,
    NextStep,
    Stat,
)
from superapp.apps.admin_portal.ui.structured_input import StructuredInput
from superapp.apps.admin_portal.ui.views import UIEditCardsMixin, UIPage
from superapp.apps.admin_portal.ui.widgets import Combo, ComboMultiple

if TYPE_CHECKING:
    from django.http import HttpRequest, HttpResponse

    from superapp.apps.admin_portal.ui.pickers import RecordPicker


SAMPLE_SITES = [
    (gettext_lazy("Berlin"), [("ber1", "BER1 · Office"), ("ber2", "BER2 · Shop")]),
    (gettext_lazy("Hamburg"), [("ham1", "HAM1 · Office"), ("ham2", "HAM2 · Warehouse")]),
    (gettext_lazy("Munich"), [("muc1", "MUC1 · Office")]),
]


SAMPLE_ICONS = {"order": "inbox", "invoice": "file", "refund": "back"}
SAMPLE_COLORS = {"retail": "teal", "wholesale": "blue", "partner": "orange"}


class SampleDialogForm(forms.Form):
    """A sample action dialog (the shape Unfold's @action(dialog=...) uses)."""

    name = forms.CharField(
        label=gettext_lazy("Type the order's name to confirm"),
        help_text=gettext_lazy("Sample only: nothing is changed."),
    )


class SampleCardForm(forms.Form):
    """The gallery's edit card: kept in the session only."""

    name = forms.CharField(label=gettext_lazy("Display name"), max_length=40)
    note = forms.CharField(
        label=gettext_lazy("Note"),
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text=gettext_lazy("Sample only: kept for this session."),
    )
    site = forms.ChoiceField(
        label=gettext_lazy("Site"),
        choices=[("", ""), *SAMPLE_SITES],
        required=False,
        widget=Combo(),
    )


class SampleRulesForm(forms.Form):
    """The structured inputs (ui.structured_input.StructuredInput) in an edit card: kept in the session only."""

    recipients = forms.CharField(
        label=gettext_lazy("Invoice copies to"),
        required=False,
        widget=StructuredInput(kind="list", value_format="lines", options={"label": gettext_lazy("Recipient")}),
        help_text=gettext_lazy("One address per row. Sample only: kept for this session."),
    )
    surcharges = forms.JSONField(
        label=gettext_lazy("Surcharges by country"),
        required=False,
        widget=StructuredInput(kind="map"),
        help_text=gettext_lazy("A name and a value per row; JSON underneath."),
    )

    def clean_surcharges(self) -> Any:
        value = self.cleaned_data.get("surcharges")
        if value not in (None, "") and not isinstance(value, dict):
            raise forms.ValidationError(gettext_lazy("Enter names and values (a JSON object)."))
        return value or {}


SAMPLE_COLUMNS = [
    ("number", gettext_lazy("Invoice")),
    ("customer", gettext_lazy("Customer")),
    ("status", gettext_lazy("Status")),
    ("site", gettext_lazy("Site")),
    ("issued", gettext_lazy("Issued")),
    ("total", gettext_lazy("Total")),
]
SAMPLE_DEFAULT_HIDDEN = ["site"]

SAMPLE_CONFIG_BEFORE = """[invoices]
prefix = "INV"
due_days = 14
reminder_days = [7, 14]
footer = "Thank you for your order."

[shipping]
carrier = "standard"
free_from = 50
"""
SAMPLE_CONFIG_AFTER = """[invoices]
prefix = "INV"
due_days = 30
reminder_days = [7, 21, 28]
footer = "Thank you for your order."

[shipping]
carrier = "express"
free_from = 75
insured = true
"""


def sample_diff() -> diffs.DiffView:
    """A config file and a record's fields before and after (sample data)."""
    return diffs.build(
        [
            diffs.Change("config/billing.toml", SAMPLE_CONFIG_BEFORE, SAMPLE_CONFIG_AFTER),
            diffs.Change(
                "customer",
                '{"name": "Acme GmbH", "price_list": "Retail", "credit_limit": 5000}',
                '{"name": "Acme GmbH", "price_list": "Wholesale", "credit_limit": 8000, "vat_id": "DE123456789"}',
                kind=diffs.FIELDS,
                title=str(_("Customer C-10992")),
            ),
            diffs.Change("templates/invoice_footer.txt", "", "Bank: Example Bank\nIBAN: DE00 0000 0000 0000 0000 00\n"),
            diffs.Change("secrets/payment_api_key", "old", "new", secret=True),
        ]
    )


class SampleSelectForm(forms.Form):
    """The searchable selector (ui.widgets.Combo) with sample choices."""

    site = forms.ChoiceField(
        label=gettext_lazy("Site"),
        choices=[("", ""), *SAMPLE_SITES],
        required=False,
        widget=Combo(),
    )
    labels = forms.MultipleChoiceField(
        label=gettext_lazy("Labels"),
        required=False,
        choices=[("urgent", "urgent"), ("finance", "finance"), ("export", "export"), ("vip", "vip")],
        widget=ComboMultiple(),
    )
    kind = forms.ChoiceField(
        label=gettext_lazy("Kind"),
        choices=[("order", gettext_lazy("Order")), ("invoice", gettext_lazy("Invoice")),
                 ("refund", gettext_lazy("Refund"))],
        widget=Combo(option_attrs=lambda value: {"data-icon": SAMPLE_ICONS.get(value, "file")}),
    )  # fmt: skip
    group = forms.ChoiceField(
        label=gettext_lazy("Group"),
        choices=[("", ""), ("retail", "retail"), ("wholesale", "wholesale"), ("partner", "partner")],
        required=False,
        widget=Combo(option_attrs=lambda value: {"data-color": SAMPLE_COLORS.get(value, "")}),
    )
    density = forms.ChoiceField(
        label=gettext_lazy("Rows per page"),
        choices=[("25", "25"), ("50", "50"), ("100", "100")],
        initial="50",
        widget=forms.Select(),  # a plain select: upgraded in the browser too
    )


def _dialog(request: HttpRequest) -> HttpResponse:
    form = SampleDialogForm(request.POST or None)
    dialog = confirm_dialog(
        _("Cancel the order"),
        _("Cancel the order"),
        description=_("The order is cancelled and its items go back to stock."),
        danger=True,
    )
    context = {"form": form, "dialog": dialog, "form_submit_text": dialog["form_submit_text"]}
    return TemplateResponse(request, "unfold/helpers/dialog.html", context)


class GalleryPage(UIEditCardsMixin, UIPage):
    """Every component with sample data (a UIPage with an edit card)."""

    title = gettext_lazy("Component gallery")
    permission = None  # every user the admin lets in
    template_name = "ui/gallery/index.html"
    edit_cards: ClassVar[dict[str, type[forms.BaseForm]]] = {"sample": SampleCardForm, "rules": SampleRulesForm}
    initial: ClassVar[dict[str, dict[str, Any]]] = {
        "sample": {"name": "INV-2026-0042"},
        "rules": {
            "recipients": "billing@example.com\naccounts@example.com",
            "surcharges": {"AT": "4.90", "CH": "9.90"},
        },
    }

    def get_card_form_kwargs(self, card: str) -> dict[str, Any]:
        stored = self.request.session.get(f"ui_gallery_{card}") or self.initial[card]
        return {"initial": stored}

    def save_card(self, card: str, form: forms.BaseForm) -> None:
        self.request.session[f"ui_gallery_{card}"] = form.cleaned_data

    def hidden_columns(self) -> list[str]:
        stored = self.request.session.get("ui_gallery_columns")
        return list(SAMPLE_DEFAULT_HIDDEN if stored is None else stored)

    def picker(self, request: HttpRequest) -> RecordPicker | None:
        """The record picker an app offers as its sample (pickers.provide_sample), if any."""
        from superapp.apps.admin_portal.ui.pickers import sample  # noqa: PLC0415

        return sample(request, reverse("admin:ui_gallery"), "g-pick")

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        picker = self.picker(request)
        part = picker.respond() if picker else None
        if part is not None:
            return part
        if request.GET.get("toast"):
            messages.success(request, _("Saved. This is a toast."))
            messages.warning(request, _("A warning stays in the page until you leave it."))
            return HttpResponseRedirect(reverse("admin:ui_gallery"))
        if request.GET.get("part") == "dialog":
            return _dialog(request)
        if request.GET.get("part") in gallery_exchange.PARTS:
            return gallery_exchange.respond(request, request.GET["part"])
        return super().get(request, *args, **kwargs)

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.GET.get("part") == "dialog":
            return _dialog(request)
        if request.GET.get("part") in gallery_exchange.PARTS:
            return gallery_exchange.respond(request, request.GET["part"])
        if COLUMNS_FIELD in request.POST:  # the sample column chooser: kept in the session
            shown = set(request.POST.getlist("columns"))
            request.session["ui_gallery_columns"] = [n for n, _l in SAMPLE_COLUMNS[1:] if n not in shown]
            return HttpResponseRedirect(f"{reverse('admin:ui_gallery')}#g-columns")
        return super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(_samples(self.request))
        picker = self.picker(self.request)
        context["picker"] = picker.context() if picker else None
        hidden = self.hidden_columns()
        context["column_choice"] = [
            (name, label, index == 0 or name not in hidden, index == 0)
            for index, (name, label) in enumerate(SAMPLE_COLUMNS)
        ]
        context["columns_field"] = COLUMNS_FIELD
        context["sample_columns"] = [
            (name, label) for index, (name, label) in enumerate(SAMPLE_COLUMNS) if index == 0 or name not in hidden
        ]
        return context


def _samples(request: HttpRequest) -> dict[str, Any]:
    here = reverse("admin:ui_gallery")
    now = timezone.now()
    return {
        "crumbs": [Crumb(_("Home"), reverse("admin:index")), Crumb(_("Component gallery"))],
        "stats": [
            Stat(_("Paid"), 1, of=1, context=_("100% of all"), icon="check"),
            Stat(_("Open alerts"), 2, context=_("1 about payments"), icon="bell", href=here),
            Stat(_("Overdue"), 0, context=_("None"), icon="clock"),
            Stat(_("To review"), 2, context=_("Waiting for you"), icon="branch"),
        ],
        # A whole in pieces (ui/components/bar.html segments): fill, x, width (0-100).
        "bar_pieces": [
            {"fill": "fill-ok-dot", "x": 0, "width": 60},
            {"fill": "fill-neutral-dot", "x": 60, "width": 25},
            {"fill": "fill-info-dot", "x": 85, "width": 15},
        ],
        "details": [
            DetailRow(_("Name"), "INV-2026-0042", mono=True, copy=True),
            DetailRow(_("Site"), "BER1", href=here),
            DetailRow(_("Customer number"), "C-10992", mono=True),
            DetailRow(_("Notes"), None),
            DetailRow(_("Price list"), _("Retail"), hint=_("From the customer group retail")),
        ],
        "next_step": NextStep(
            _("Add a payment method"),
            _("Orders can be created, but not paid, until then."),
            Action(_("Open the payment settings"), href=here, icon="arrow", variant="primary"),
        ),
        "menu_items": [
            MenuItem(_("Import"), href=here, icon="upload"),
            MenuItem(_("Export"), href=here, icon="download"),
            MenuItem(separator=True),
            MenuItem(_("Cancel the order"), icon="trash", danger=True),
        ],
        "seg_choices": [
            Choice("25", "25"),
            Choice("50", "50"),
            Choice("100", "100"),
        ],
        "view_choices": [
            Choice("all", _("All"), count=12, href=f"{here}?view=all"),
            Choice("open", _("Open"), count=3, href=f"{here}?view=open"),
            Choice("overdue", _("Overdue"), count=0, href=f"{here}?view=overdue"),
        ],
        "view": request.GET.get("view", "all"),
        "table_rows": [
            {
                "name": "INV-2026-0042",
                "href": f"{here}?row=INV-2026-0042",
                "tone": "ok",
                "status": _("Paid"),
                "site": "BER1",
            },
            {
                "name": "INV-2026-0043",
                "href": f"{here}?row=INV-2026-0043",
                "tone": "warn",
                "status": _("Overdue"),
                "site": "BER1",
            },
        ],
        "times": [
            now - dt.timedelta(seconds=20),
            now - dt.timedelta(minutes=5),
            now - dt.timedelta(hours=6),
            now - dt.timedelta(days=1, hours=2),
            now - dt.timedelta(days=12),
            now - dt.timedelta(days=95),
        ],
        "icons": sorted(PATHS),
        "tones": ["ok", "warn", "bad", "info", "neutral", "brand"],
        "label_types": ["success", "warning", "danger", "info", "primary", ""],
        "dialog_url": f"{here}?part=dialog",
        "import_url": f"{here}?part=import",
        "export_url": f"{here}?part=export",
        "toast_url": f"{here}?toast=1",
        "select_form": SampleSelectForm(request.GET or None, prefix="g"),
        "diff_view": sample_diff(),
        "invoices": [
            {
                "number": "INV-2026-0042",
                "customer": "Acme GmbH",
                "status": ("ok", _("Paid")),
                "site": "BER1",
                "issued": now - dt.timedelta(days=3),
                "total": "1,240.00",
            },
            {
                "number": "INV-2026-0043",
                "customer": "Nordlicht KG",
                "status": ("warn", _("Overdue")),
                "site": "HAM2",
                "issued": now - dt.timedelta(days=41),
                "total": "312.50",
            },
        ],  # fmt: skip
        "now": now,
    }
