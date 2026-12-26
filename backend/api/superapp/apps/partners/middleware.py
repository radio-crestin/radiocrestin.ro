"""PartnerGuardMiddleware: a partner reaches only its own part of the admin (/portal/), and the first steps first."""
from __future__ import annotations

from functools import cache

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse

from . import access
from .partner_admin import PartnerModelAdmin, is_partner_safe

# The admin's own pages a partner may open: its account, the shell (search, shortcuts, notifications, appearance)
# and the dashboard's widgets (each checks its own permission). Each is the signed-in person's own or shows only
# what the person may see. And the mailed link's page (signed in as its partner: to the admin).
PARTNER_ADMIN_URLS = frozenset({
    'index', 'login', 'logout', 'partners_access', 'partners_common_passwords', 'jsi18n',
    'password_change', 'password_change_done',
    'ui_favicon', 'ui_shortcuts', 'ui_preferences', 'search',
    'notifications', 'notifications_panel', 'notifications_poll', 'notifications_read_all', 'notifications_read',
    'notifications_dismiss',
    'settings', 'settings_personal', 'settings_profile', 'settings_appearance', 'settings_appearance_apply',
    # Personal details' dialogs (admin_portal 0.15, authentication 0.9): the name, the language, the person's own
    # passkeys, two-step methods, connected accounts and sessions.
    'settings_profile_edit', 'authentication_profile_remove_passkey', 'authentication_profile_remove_app',
    'authentication_profile_add_method', 'authentication_profile_default_method', 'authentication_profile_disconnect',
    'authentication_profile_sign_out_others', 'authentication_profile_sign_out_session',
    'settings_notifications', 'settings_notifications_apply',
    'ui_dashboard_widget', 'ui_dashboard_catalogue', 'ui_dashboard_layout',
})
# What a partner on its first steps may open besides them (the step pages send it to its step themselves).
DURING_STEPS = frozenset({
    'partners_start_owner', 'partners_start_representative', 'partners_start_terms', 'partners_access',
    'partners_common_passwords', 'logout', 'jsi18n', 'ui_favicon', 'ui_preferences',
    'notifications_panel', 'notifications_poll', 'notifications_read_all', 'notifications_read',
    'notifications_dismiss', 'settings_appearance_apply',
})
# What a partner admin's URLs leave out: the staff tools PartnerModelAdmin turns off.
STAFF_ONLY_SUFFIXES = (
    'delete', 'history', 'field', 'metadata', 'note_add', 'note_pin', 'note_delete',
    'import', 'process_import', 'import_template', 'export',
)


@cache
def admin_root() -> str:
    return reverse('admin:index')


@cache
def partner_admin_urls() -> frozenset[str]:
    """The URL names of every partner admin's pages (its own actions included), without the staff tools."""
    from superapp.apps.admin_portal.sites import superapp_admin_site

    names = set()
    for model, model_admin in superapp_admin_site._registry.items():
        if not isinstance(model_admin, PartnerModelAdmin):
            continue
        base = f'{model._meta.app_label}_{model._meta.model_name}'
        denied = {f'{base}_{suffix}' for suffix in STAFF_ONLY_SUFFIXES}
        names.update(pattern.name for pattern in model_admin.get_urls() if pattern.name and pattern.name not in denied)
    return frozenset(names)


def partner_may_open(request, view_func) -> bool:
    match = request.resolver_match
    if match is None or match.namespace != 'admin':
        return False  # the admin's address, outside its site: mass edit, chained selects
    if match.url_name is None:
        return True  # the admin's catch-all: a redirect to a page that is guarded in turn, or a 404
    return (match.url_name in PARTNER_ADMIN_URLS or match.url_name in partner_admin_urls()
            or is_partner_safe(view_func))


# Where a partner may be sent after signing in (landing): its own pages, but not its lists, Home or the account pages.
NOT_A_LANDING = frozenset({
    'index', 'login', 'logout', 'partners_access', 'partners_common_passwords', 'partners_account_deleted',
})


def landing(wanted: str | None) -> str:
    """Where a partner goes after signing in (the user: "after login go to homepage"): Home, unless `wanted`
    (?next=, a safe address) is one of its own pages that isn't a list, say a review from a link in an email."""
    from urllib.parse import urlsplit

    from django.urls import Resolver404, resolve

    if wanted:
        try:
            match = resolve(urlsplit(wanted).path)
        except Resolver404:
            match = None
        if (match is not None and match.namespace == 'admin' and match.url_name not in NOT_A_LANDING
                and not (match.url_name or '').endswith('_changelist')
                and (match.url_name in partner_admin_urls() or is_partner_safe(match.func))):
            return wanted
    return admin_root()


class PartnerGuardMiddleware:
    """A partner signed in to the admin opens only its own pages (`partner_view`, the partner admins) and the
    admin's pages listed in PARTNER_ADMIN_URLS; anything else of the admin answers 403. Until its first steps are
    done (terms, owner) every other page sends it to the step it is on. Staff are not touched."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.path_info.startswith(admin_root()) or not access.is_partner_request(request):
            return None
        if not partner_may_open(request, view_func):
            raise PermissionDenied
        from .views.pages import current_step, step_url

        account = access.account_for(request)
        if request.resolver_match.url_name not in DURING_STEPS and current_step(account) is not None:
            return redirect(step_url(account))
        return None
