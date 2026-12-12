"""The TV apps' background pictures: disable one to take it out of every TV within a day (within two hours on the
apps that ask for the season's pictures, 50 at a time). The list shows each picture with its description; time of day,
season and on/off stay editable in the list. Each is copied into our bucket (copy_url)."""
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


# The TV apps' backgrounds, one entry in the sidebar: the pictures and the looping videos as tabs.
BACKGROUNDS_SECTION = (_('Background images'), ('radio_crestin.backgroundimage', 'radio_crestin.backgroundvideo'))


@admin.register(BackgroundImage, site=superapp_admin_site)
class BackgroundImageAdmin(SuperAppModelAdmin):
    list_display = ['picture_cell', 'time_of_day', 'season', 'category_names', 'photographer', 'enabled', 'updated_at']
    default_hidden_columns = ('updated_at',)
    list_editable = ['time_of_day', 'season', 'enabled']
    list_filter = ['enabled', 'time_of_day', 'season', 'categories']
    search_fields = ['description', 'photographer', 'image_url']
    autocomplete_fields = ['categories']
    readonly_fields = ['large_preview', 'copy_url', 'created_at', 'updated_at']
    ordering = ['id']
    fieldsets = (
        (_('Picture'), {'fields': ('large_preview', 'image_url', 'copy_url', 'description')}),
        (_('Shown'), {'fields': ('time_of_day', 'season', 'categories', 'enabled')}),
        (_('Credit'), {'fields': ('photographer', 'source_url')}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_quick_filters = (QuickFilter('disabled', _('Disabled'), q=Q(enabled=False)),)
    ui_empty_text = _('The TV apps show these pictures behind the player, shuffled.')
    ui_section = BACKGROUNDS_SECTION

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('categories')

    def get_ui_search_placeholder(self, request):
        return _('Search by description or photographer')

    @display(description=_('Categories'))
    def category_names(self, obj):
        return ', '.join(category.name for category in obj.categories.all()) or '—'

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
        return [DetailRow(_('Shown'), obj.get_time_of_day_display()), DetailRow(_('Season'), obj.get_season_display()),
                DetailRow(_('Photographer'), credit or None)]
