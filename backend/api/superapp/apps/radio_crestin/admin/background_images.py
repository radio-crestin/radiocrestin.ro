"""The TV apps' background pictures: disable one to take it out of every TV within a day. The list shows each
picture with its description; time of day and on/off stay editable in the list."""
from django.contrib import admin
from django.db.models import Q
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..models import BackgroundImage
from ..services.background_images import sized_url
from .picture_cells import picture, picture_name


@admin.register(BackgroundImage, site=superapp_admin_site)
class BackgroundImageAdmin(SuperAppModelAdmin):
    list_display = ['picture_cell', 'time_of_day', 'photographer', 'enabled', 'updated_at']
    list_editable = ['time_of_day', 'enabled']
    list_filter = ['enabled', 'time_of_day']
    search_fields = ['description', 'photographer', 'image_url']
    readonly_fields = ['large_preview', 'created_at', 'updated_at']
    ordering = ['id']
    fieldsets = (
        (_('Picture'), {'fields': ('large_preview', 'image_url', 'description')}),
        (_('Shown'), {'fields': ('time_of_day', 'enabled')}),
        (_('Credit'), {'fields': ('photographer', 'source_url')}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_quick_filters = (QuickFilter('disabled', _('Disabled'), q=Q(enabled=False)),)
    ui_empty_text = _('The TV apps show these pictures behind the player, shuffled.')

    def get_ui_search_placeholder(self, request):
        return _('Search by description or photographer')

    @display(description=_('Picture'), ordering='description')
    def picture_cell(self, obj):
        return picture_name(sized_url(obj.image_url, 96), obj.description or obj.image_url)

    @display(description=_('Picture'))
    def large_preview(self, obj):
        return picture(sized_url(obj.image_url, 960), obj.description) if obj and obj.pk else ''
    large_preview.ui_wide = True

    def get_ui_detail_title(self, request, obj):
        return obj.description or _('Background picture %(id)s') % {'id': obj.pk}

    def get_ui_detail_facts(self, request, obj):
        credit = obj.photographer
        if credit and obj.source_url:
            credit = format_html('<a class="el-link" href="{}" target="_blank" rel="noopener">{}</a>',
                                 obj.source_url, obj.photographer)
        return [DetailRow(_('Shown'), obj.get_time_of_day_display()), DetailRow(_('Photographer'), credit or None)]
