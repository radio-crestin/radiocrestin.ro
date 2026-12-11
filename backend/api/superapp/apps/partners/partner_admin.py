"""The partners' own admin pages: their base class and the mark the guard (middleware.py) lets through.

    class PartnerStationAdmin(PartnerModelAdmin):        # on a proxy model, never the staff admin's
        partner_permissions = ('view', 'change')         # the "Parteneri" group's permissions on this model
        fields = ('title', 'website')                     # only what it names is shown
        def partner_queryset(self, request, queryset):   # the partner's rows only (access.owner_for(request))
            return queryset.filter(owner=owner_for(request))

    @partner_view                                         # a function view (signed-in partner, else 403)
    def my_page(request): ...

    @partner_view                                         # a page of the theme (UIPage, UIFormPage)
    class MyPage(UIPage): ...

Staff never see these pages (403), and partners see nothing else: see the guard.
"""
from __future__ import annotations

from functools import wraps

from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied
from django.http import Http404

from superapp.apps.admin_portal.admin import SuperAppModelAdmin

from . import access

PARTNER_SAFE = 'partner_safe'


def partner_view(view):
    """Opens a view to partners only, and marks it for the guard. A function view, or a page class of the theme
    (its `permission` becomes "a partner")."""
    if isinstance(view, type):
        if not hasattr(view, 'permission'):
            raise TypeError(f'{view.__name__}: partner_view takes a function or a page of the theme (UIPage)')
        view.permission = staticmethod(access.is_partner_request)
        setattr(view, PARTNER_SAFE, True)
        return view

    @wraps(view)
    def partner_only(request, *args, **kwargs):
        if not access.is_partner_request(request):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    setattr(partner_only, PARTNER_SAFE, True)
    return partner_only


def is_partner_safe(view_func) -> bool:
    """Whether the resolved view is marked by `partner_view` (as_view() and admin_view keep the mark)."""
    return bool(getattr(view_func, PARTNER_SAFE, False)
                or getattr(getattr(view_func, 'view_class', None), PARTNER_SAFE, False))


class PartnerModelAdmin(SuperAppModelAdmin):
    """The base of every partner admin: a partner's own rows (`partner_queryset`) and only the fields it names
    (`fields`), and none of the staff tools: no bulk actions, deleting, history, notes, inline edits, metadata,
    import or export, no activity. Only partners open it; staff have their own admins."""

    partner_safe = True
    # The "Parteneri" group's permissions on this model (access.sync_group): "view", "change", "add".
    partner_permissions: tuple[str, ...] = ('view',)
    # Only partners of this kind ("station": station owners, "producer": music producers); None: every partner.
    partner_kind: str | None = None

    actions = None
    list_editable = ()
    ui_row_edit = False
    ui_notes = False
    ui_activity = False
    ui_events = False
    ui_metadata_field = None
    ui_filters = False

    def get_fields(self, request, obj=None):
        """Only the fields the admin names (`fields`): a model's other columns (keys, settings) are staff's. Fails
        closed: none named, none shown."""
        return list(self.fields or ())

    def get_readonly_fields(self, request, obj=None):
        """Every field is read-only unless the admin lets partners change this model."""
        if 'change' in self.partner_permissions or 'add' in self.partner_permissions:
            return super().get_readonly_fields(request, obj)
        return tuple(self.get_fields(request, obj))

    def get_fields(self, request, obj=None):
        """Only the fields the admin names (`fields`): a model's other columns (keys, settings) are staff's. Fails
        closed: none named, none shown."""
        return list(self.fields or ())

    def get_readonly_fields(self, request, obj=None):
        """Every field is read-only unless the admin lets partners change this model."""
        if 'change' in self.partner_permissions or 'add' in self.partner_permissions:
            return super().get_readonly_fields(request, obj)
        return tuple(self.get_fields(request, obj))

    def partner_queryset(self, request, queryset):
        """The rows this partner may see. Fails closed: a partner admin that doesn't say shows nothing."""
        return queryset.none()

    def get_queryset(self, request):
        return self.partner_queryset(request, super().get_queryset(request))

    def is_its_partner(self, request) -> bool:
        """A partner of this admin's kind."""
        kinds = {None: access.is_partner_request, 'station': access.is_station_owner, 'producer': access.is_producer}
        return kinds[self.partner_kind](request)

    def has_module_permission(self, request):
        return self.is_its_partner(request)

    def has_view_permission(self, request, obj=None):
        return self.is_its_partner(request) and super().has_view_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return (
            'change' in self.partner_permissions
            and self.is_its_partner(request)
            and super().has_change_permission(request, obj)
        )

    def has_add_permission(self, request):
        return 'add' in self.partner_permissions and self.is_its_partner(request) and super().has_add_permission(
            request)

    def has_delete_permission(self, request, obj=None):
        return False

    def has_import_permission(self, request, *args, **kwargs):
        return False

    def has_export_permission(self, request, *args, **kwargs):
        return False

    def get_actions(self, request):
        return {}

    def get_ui_timeline(self, request, obj):
        return []  # staff's names and edits are not the partner's to read

    def change_view(self, request, object_id, form_url='', extra_context=None):
        # Staff: 403, as on the list. Another partner's row, or none: 404 (Django's admin would redirect to the home
        # page, naming the id).
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        if self.get_object(request, unquote(object_id)) is None:
            raise Http404
        return super().change_view(request, object_id, form_url, extra_context)

    def history_view(self, request, object_id, extra_context=None):
        raise PermissionDenied

    def delete_view(self, request, object_id, extra_context=None):
        raise PermissionDenied
