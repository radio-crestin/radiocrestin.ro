"""The audit trail page: read-only list with tabs (all, changes, sign-ins, failures), filters, search and a CSV export
of the filtered list (itself audited).

The page needs ``admin_portal.view_auditevent``, the export ``admin_portal.export_auditevent``. No sidebar entry is
added: sidebar.py's docstring adds this page as its example.
"""

import csv
import json

from django.apps import apps
from django.contrib import admin
from django.contrib.admin.options import IncorrectLookupParameters
from django.db.models import Q
from django.http import HttpResponseRedirect, StreamingHttpResponse
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.decorators import action

from ..admin import SuperAppModelAdmin
from ..sites import superapp_admin_site
from ..utils.post_actions import shows_own_page
from .labels import humanize_action, registered_label
from .models import AuditEvent, Category, Result
from .services import record

VERBS = {"create": _("Added"), "change": _("Changed"), "delete": _("Deleted")}
ACTIONS = {
    "auth.sign_in": _("Signed in"),
    "auth.sign_out": _("Signed out"),
    "auth.sign_in_failed": _("Sign-in failed"),
    "audit.export": _("Audit trail exported"),
    "data.import": _("Imported"),
    "data.export": _("Exported"),
}
RESULT_LABELS = {Result.SUCCESS: "success", Result.DENIED: "warning", Result.FAILED: "danger"}
# The tabs: each a filter on the list (?kind=...).
KINDS = {
    "changes": (_("Changes"), Q(category__in=[Category.CHANGE, Category.ACTION])),
    "sign_ins": (_("Sign-ins"), Q(category=Category.SIGN_IN)),
    "failures": (_("Failures"), ~Q(result=Result.SUCCESS)),
}
CSV_COLUMNS = (
    "id",
    "at",
    "actor_label",
    "category",
    "action",
    "object_type",
    "object_id",
    "object_label",
    "result",
    "source_address",
    "details",
)
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _model_name(object_type: str) -> str:
    try:
        return str(apps.get_model(object_type)._meta.verbose_name)
    except (LookupError, ValueError):
        return object_type


def describe(event: AuditEvent) -> str:
    """What happened, in words.

    An app's registered label, the built-in names, or a readable form of the key."""
    registered = registered_label(event.action)
    if registered is not None:
        return registered
    if event.action in ACTIONS:
        return str(ACTIONS[event.action])
    if event.category == Category.CHANGE:
        verb = event.action.rsplit(".", 1)[-1]
        if verb in VERBS:
            return f"{VERBS[verb]}: {_model_name(event.object_type)}"
    # Admin actions ("<app>.<model>.action.<name>") always carry their model.
    if event.category == Category.ACTION and event.object_type:
        name = (event.details or {}).get("action") or event.action.rsplit(".", 1)[-1]
        ran = event.result == Result.SUCCESS  # a refused or failed run is only an attempt
        words = _("Ran “%(action)s” on %(model)s") if ran else _("Tried “%(action)s” on %(model)s")
        return words % {"action": name, "model": _model_name(event.object_type)}
    return humanize_action(event.action)


def _csv_cell(value) -> str:
    """A cell a spreadsheet won't run as a formula."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(FORMULA_START) else text


class _Echo:
    def write(self, value):
        return value


class KindFilter(admin.SimpleListFilter):
    title = _("kind")
    parameter_name = "kind"

    def lookups(self, request, model_admin):
        return [(key, label) for key, (label, _q) in KINDS.items()]

    def queryset(self, request, queryset):
        kind = KINDS.get(self.value() or "")
        return queryset.filter(kind[1]) if kind else queryset


@admin.register(AuditEvent, site=superapp_admin_site)
class AuditEventAdmin(SuperAppModelAdmin):
    audit_admin = False  # nothing to change here; exports are recorded by export_csv itself
    list_display = ("at", "actor_label", "what", "object_shown", "result_label", "source_address")
    list_filter = (KindFilter, "result", "category", ("at", admin.DateFieldListFilter))
    search_fields = ("actor_label", "action", "object_label", "object_id", "object_type")
    date_hierarchy = "at"
    list_per_page = 50
    show_full_result_count = False  # COUNT(*) on a table that only grows
    actions = None
    actions_list = ["export_csv"]
    fields = (
        "at",
        "actor_label",
        "what",
        "category",
        "action",
        "result_label",
        "object_type",
        "object_id",
        "object_label",
        "source_address",
        "details_shown",
    )
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    # The import-export buttons stay off: the trail is never imported, and export_csv exports it.
    def has_import_permission(self, request, *args, **kwargs):
        return False

    def has_export_permission(self, request, *args, **kwargs):
        return False

    def has_export_csv_permission(self, request):
        opts = self.model._meta
        return self.has_view_permission(request) and request.user.has_perm(f"{opts.app_label}.export_{opts.model_name}")

    @admin.display(description=_("what"), ordering="action")
    def what(self, obj):
        return format_html('<span title="{}">{}</span>', obj.action, describe(obj))

    @admin.display(description=_("object"), ordering="object_label")
    def object_shown(self, obj):
        return obj.object_label or obj.object_id or "–"

    @admin.display(description=_("result"), ordering="result")
    def result_label(self, obj):
        return render_to_string(
            "unfold/helpers/label.html",
            {"text": obj.get_result_display(), "type": RESULT_LABELS.get(obj.result, "")},
        )

    @admin.display(description=_("details"))
    def details_shown(self, obj):
        text = json.dumps(obj.details or {}, indent=2, ensure_ascii=False, sort_keys=True, default=str)
        return format_html('<pre class="text-sm whitespace-pre-wrap">{}</pre>', text)

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        # The export link carries the list's filters and search, so it exports what the list shows.
        query = request.GET.urlencode()
        context = getattr(response, "context_data", None)
        if query and context:
            export = reverse(f"{self.admin_site.name}:{self._export_url_name()}")
            for item in context.get("actions_list") or []:
                if isinstance(item, dict) and item.get("path") == export:
                    item["path"] = f"{export}?{query}"
        return response

    def _export_url_name(self) -> str:
        opts = self.model._meta
        return f"{opts.app_label}_{opts.model_name}_export_csv"

    @shows_own_page  # a download: changes nothing, stays a link with POST-only actions on
    @action(description=_("Export CSV"), url_path="export-csv", permissions=["export_csv"], icon="download")
    def export_csv(self, request):
        """The list as it is filtered and searched, as CSV (formula-escaped), newest first."""
        try:
            changelist = self.get_changelist_instance(request)
        except IncorrectLookupParameters:
            changelist_url = reverse(f"{self.admin_site.name}:{self.model._meta.app_label}_auditevent_changelist")
            return HttpResponseRedirect(f"{changelist_url}?e=1")
        queryset = changelist.get_queryset(request).order_by("-at", "-id")
        exported = record(
            "audit.export",
            category=Category.EXPORT,
            request=request,
            details={"filters": dict(request.GET.lists()), "rows": queryset.count()},
        )
        queryset = queryset.filter(pk__lt=exported.pk)  # the list as it was, without this export's own entry
        writer = csv.writer(_Echo())

        def rows():
            yield writer.writerow(CSV_COLUMNS)
            for event in queryset.iterator(chunk_size=2000):
                values = [getattr(event, column) for column in CSV_COLUMNS]
                values[CSV_COLUMNS.index("details")] = json.dumps(event.details, ensure_ascii=False, default=str)
                yield writer.writerow([_csv_cell(value) for value in values])

        stamp = timezone.now().strftime("%Y%m%d-%H%M%S")
        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="audit-trail-{stamp}.csv"'
        return response
