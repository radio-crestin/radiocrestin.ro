"""Posts: the latest articles of the stations that publish a feed (a station's news on its page). Read from the
stations' feeds, or written by their owners in the partner admin (shown once approved: partners "Content to
approve"); the list shows the newest first, with their station, and whether listeners see them."""
from datetime import timedelta

from django.contrib import admin
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _, pgettext
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..models import HiddenBy, PostSource, Posts


def last_week_q():
    return Q(published__gte=timezone.now() - timedelta(days=7))


@admin.register(Posts, site=superapp_admin_site)
class PostsAdmin(SuperAppModelAdmin):
    list_display = ['title_short', 'station_link', 'source', 'shown_badge', 'published', 'created_at']
    list_filter = ['station', 'source', 'hidden', 'published', 'created_at']
    search_fields = ['title', 'description', 'station__title']
    autocomplete_fields = ['station']
    readonly_fields = ['hidden_by', 'owner_edited_at', 'created_at', 'updated_at']
    list_select_related = ['station']
    ordering = ['-published']
    list_per_page = 25
    show_full_result_count = False
    fieldsets = (
        (_('Post'), {'fields': ('title', 'description', 'link', 'published', 'station')}),
        (_('Visibility'), {'fields': ('hidden', 'hidden_by', 'source', 'owner_edited_at')}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_quick_filters = (
        QuickFilter('last-week', _('Last 7 days'), q=last_week_q),
        QuickFilter('hidden', _('Hidden'), q=Q(hidden=True)),
        QuickFilter('owners', _('From station owners'), q=Q(source=PostSource.OWNER) | Q(owner_edited_at__isnull=False)),
    )
    ui_empty_text = _('Posts appear here when a station’s feed is read.')

    def save_model(self, request, obj, form, change):
        """Saved hidden here, it is the team's to show again, never its owner's (partners services/content_changes.py),
        even if the owner hid it first."""
        obj.hidden_by = HiddenBy.STAFF if obj.hidden else ''
        super().save_model(request, obj, form, change)

    def get_ui_search_placeholder(self, request):
        return _('Search by title or station')

    @display(description=_('Title'), ordering='title')
    def title_short(self, obj):
        return obj.title  # whole: the table's primary column wraps it to 2 lines, the rest in the cell's title

    @display(description=_('Status'), label={'shown': 'success', 'hidden': ''})
    def shown_badge(self, obj):
        return ('hidden', _('Hidden')) if obj.hidden else ('shown', pgettext('visible to listeners', 'Shown'))

    @display(description=_('Station'), ordering='station__title')
    def station_link(self, obj):
        url = reverse('admin:radio_crestin_stations_change', args=(obj.station_id,))
        return format_html('<a class="el-link" href="{}">{}</a>', url, obj.station.title)

    def get_ui_detail_title(self, request, obj):
        return obj.title

    def get_ui_detail_facts(self, request, obj):
        return [
            DetailRow(_('Station'), self.station_link(obj)),
            DetailRow(_('Link'), format_html('<a class="el-link" href="{}" target="_blank" rel="noopener">{}</a>',
                                             obj.link, obj.link) if obj.link else None),
        ]
