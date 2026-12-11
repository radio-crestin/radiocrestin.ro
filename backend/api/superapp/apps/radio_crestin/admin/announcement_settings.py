"""Announcement settings: one row (how the card rotates, how many show at once, the preview token). Its list opens the
row itself, a settings page; "Rotate preview token" asks in a dialog and acts on POST."""
import unfold.decorators
from django.contrib import admin
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow
from superapp.apps.admin_portal.ui.record import DetailSection
from superapp.apps.admin_portal.ui.record_actions import ObjectAction
from superapp.apps.admin_portal.utils.post_actions import shows_own_page

from ..models import AnnouncementSettings
from ..models.announcement_settings import new_preview_token
from . import confirm


@admin.register(AnnouncementSettings, site=superapp_admin_site)
class AnnouncementSettingsAdmin(SuperAppModelAdmin):
    list_display = ['__str__', 'rotation_mode', 'autoplay_seconds', 'max_per_load', 'updated_at']
    fieldsets = (
        (_('Card'), {'fields': ('rotation_mode', 'autoplay_seconds', 'max_per_load')}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    readonly_fields = ['created_at', 'updated_at']
    actions_detail = ['rotate_preview_token']
    ui_edit_action = 'menu'

    def has_add_permission(self, request):
        # A single row: block adding a second one.
        return not AnnouncementSettings.objects.exists() and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        """The settings are one row: the list opens it (an empty table only before it exists)."""
        settings = AnnouncementSettings.objects.order_by('pk').first()
        if request.method == 'GET' and settings is not None and not request.GET:
            return redirect(reverse('admin:radio_crestin_announcementsettings_change', args=(settings.pk,)))
        return super().changelist_view(request, extra_context)

    def get_ui_detail_title(self, request, obj):
        return _('Announcement settings')

    def get_ui_detail_facts(self, request, obj):
        return []

    def get_ui_detail_sections(self, request, obj):
        """The preview links: announcements with the Preview status show only through them."""
        return [DetailSection(str(_('Preview links')), [
            DetailRow(_('Website'), obj.website_preview_url, href=obj.website_preview_url),
            DetailRow(_('App'), obj.app_preview_url, copy=True),
        ])]

    def get_object_actions(self, request, obj):
        """"Rotate preview token" asks in a dialog over the page; then Edit and the history."""
        url = reverse('admin:radio_crestin_announcementsettings_rotate_preview_token', args=(obj.pk,))
        rest = [action for action in super().get_object_actions(request, obj) if action.url != url]
        if not self.has_change_permission(request, obj):
            return rest
        return [ObjectAction(_('Rotate preview token'), url, container='dialog', size='sm', icon='refresh'), *rest]

    def get_ui_detail_summary(self, request, obj):
        return _('Announcements with the Preview status show only through the preview links.')

    @shows_own_page
    @unfold.decorators.action(description=_('Rotate preview token'), permissions=['change'])
    def rotate_preview_token(self, request, object_id):
        settings = get_object_or_404(AnnouncementSettings, pk=object_id)
        if request.method == 'GET' or (request.method == 'POST' and request.POST.get('confirm') != 'yes'):
            return confirm.confirm(self, request, settings, title=_('Rotate preview token?'), submit=_('Rotate'),
                                   cautious=True,
                                   lines=[_('The current preview links stop working right away; share the new ones after.')])
        if request.method != 'POST':
            return HttpResponseNotAllowed(['GET', 'POST'])
        settings.preview_token = new_preview_token()
        settings.save(update_fields=['preview_token', 'updated_at'])
        return confirm.done(self, request, settings, _('New preview token: the old preview links stopped working.'),
                            shown=True)
