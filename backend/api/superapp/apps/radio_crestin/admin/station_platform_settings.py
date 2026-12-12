"""Station platforms: one setting, shown as a settings page (no list of one row): the platforms where a station
shows only once its owner accepts its agreement, with how many stations wait for their owner now. Saving recomputes
where every station shows (signals/station_platforms.py) and says how many changed. The record's own URLs lead here.
"""
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import PageHeader
from ..forms.platform_choices import StationPlatformSettingsForm, platforms_in_words
from ..models import Platform, StationPlatformSettings, Stations
from ..services import station_platforms

TITLE = _("Station platforms")
SUMMARY = _("Where a station shows while its owner hasn't accepted its agreement yet.")
EXPLANATION = _("A station whose owner hasn't accepted its agreement yet stays off the platforms ticked here and "
                "shows on the others. Once its owner accepts, it shows on every platform its own page allows; if "
                "its owner declines, it shows nowhere.")


@admin.register(StationPlatformSettings, site=superapp_admin_site)
class StationPlatformSettingsAdmin(SuperAppModelAdmin):
    form = StationPlatformSettingsForm

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        return settings_page(self, request)

    def change_view(self, request, object_id, form_url='', extra_context=None):
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        return redirect(page_url(self))


def page_url(model_admin) -> str:
    return reverse(f'{model_admin.admin_site.name}:radio_crestin_stationplatformsettings_changelist')


def settings_page(model_admin, request):
    # Django's own changelist checks this; this page replaces it, so it checks it itself.
    if not model_admin.has_view_or_change_permission(request):
        raise PermissionDenied
    settings = StationPlatformSettings.load()
    may_change = model_admin.has_change_permission(request, settings)
    if request.method == 'POST' and not may_change:
        raise PermissionDenied
    form = StationPlatformSettingsForm(request.POST if request.method == 'POST' else None, instance=settings)
    if request.method == 'POST' and form.is_valid():
        changed = save(form)
        model_admin.log_change(request, settings, [{'changed': {'fields': ['permission_required_platforms']}}])
        messages.success(request, ngettext(
            "Saved: %(count)d station changed where it shows.", "Saved: %(count)d stations changed where they show.",
            changed) % {'count': changed})
        return redirect(page_url(model_admin))
    if not may_change:
        form.fields['permission_required_platforms'].disabled = True
    return TemplateResponse(request, 'admin/radio_crestin/stationplatformsettings/page.html', {
        **model_admin.admin_site.each_context(request),
        'opts': StationPlatformSettings._meta,
        'title': TITLE,
        'ui_page': PageHeader(title=TITLE, summary=SUMMARY),
        'explanation': EXPLANATION,
        'field': form['permission_required_platforms'],
        'failed': form.is_bound and not form.is_valid(),
        'may_change': may_change,
        'waiting': waiting_now(settings),
        'updated_at': settings.updated_at,
    })


def save(form) -> int:
    """Saves the setting (its signal recomputes every station); how many stations changed where they show."""
    before = dict(Stations.objects.values_list('pk', 'platforms'))
    form.save()
    return sum(before.get(pk) != platforms for pk, platforms in Stations.objects.values_list('pk', 'platforms'))


def waiting_now(settings) -> str:
    count = station_platforms.waiting_for_owner().count()
    required = settings.permission_required_platforms or []
    if not count:
        return str(_("No enabled station is waiting for its owner."))
    if not required:
        return ngettext(
            "%(count)d enabled station is waiting for its owner; it shows everywhere its page allows.",
            "%(count)d enabled stations are waiting for their owner; they show everywhere their page allows.",
            count) % {'count': count}
    everywhere = set(required) >= set(Platform.values)
    words = _("every platform") if everywhere else platforms_in_words(required)
    return ngettext(
        "%(count)d enabled station is waiting for its owner: it is off %(platforms)s until then.",
        "%(count)d enabled stations are waiting for their owner: they are off %(platforms)s until then.",
        count) % {'count': count, 'platforms': words}
