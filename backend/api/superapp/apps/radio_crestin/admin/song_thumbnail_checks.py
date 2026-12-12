"""Song cover checks: each cover URL a station sent, downloaded once and compared with the station and site logos
(assets/placeholder_thumbnails/), and copied into our bucket (served through the CDN). A placeholder is never shown
as a song's cover. Read-only: the copy_thumbnail task writes the rows; deleting one makes its URL be checked and copied
again."""
from django.contrib import admin
from django.db.models import Q
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..models import SongThumbnailChecks
from ..utils.cdn_proxy import proxy_image_url
from .picture_cells import picture, picture_name
from .songs import MUSIC_SECTION

RESULT_LABELS = {True: 'warning', False: 'success'}


@admin.register(SongThumbnailChecks, site=superapp_admin_site)
class SongThumbnailChecksAdmin(SuperAppModelAdmin):
    list_display = ['cover_cell', 'result_badge', 'has_copy', 'created_at']
    list_filter = ['is_placeholder', 'created_at']
    search_fields = ['url', 'sha256', 'copy_url']
    readonly_fields = ['url', 'picture_preview', 'is_placeholder', 'copy_url', 'width', 'height', 'source_bytes',
                       'copy_bytes', 'sha256', 'created_at', 'updated_at']
    fieldsets = (
        (_('Cover'), {'fields': ('picture_preview', 'url', 'is_placeholder')}),
        (_('Our copy'), {'fields': ('copy_url', 'width', 'height', 'copy_bytes')}),
        (_('File'), {'fields': ('sha256', 'source_bytes')}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only',)}),
    )
    ui_quick_filters = (
        QuickFilter('placeholders', _('Placeholders'), q=Q(is_placeholder=True)),
        QuickFilter('covers', _('Real covers'), q=Q(is_placeholder=False)),
    )
    ui_empty_text = _('A cover is checked the first time a station sends it.')
    ui_section = MUSIC_SECTION
    ui_edit_action = False
    list_per_page = 50
    show_full_result_count = False

    def get_ui_search_placeholder(self, request):
        return _('Search by URL or SHA-256')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @display(description=_('Cover'), ordering='url')
    def cover_cell(self, obj):
        return picture_name(shown(obj, 100), obj.url)

    @display(description=_('Result'), ordering='is_placeholder', label=RESULT_LABELS)
    def result_badge(self, obj):
        return obj.is_placeholder, _('Placeholder') if obj.is_placeholder else _('Cover')

    @display(description=_('Copied'), boolean=True)
    def has_copy(self, obj):
        return bool(obj.copy_url)

    @display(description=_('Picture'))
    def picture_preview(self, obj):
        return picture(shown(obj, 384), square=True) if obj and obj.url else ''
    picture_preview.ui_wide = True

    def get_ui_detail_title(self, request, obj):
        return _('Placeholder cover') if obj.is_placeholder else _('Song cover')

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('URL'), obj.url, copy=True)]


def shown(check, width):
    """Our copy through the CDN when there is one, else the station's own URL."""
    return proxy_image_url(check.copy_url, width=width, format='webp') if check.copy_url else check.url
