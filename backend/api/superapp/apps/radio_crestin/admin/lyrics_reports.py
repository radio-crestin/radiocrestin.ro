from django.contrib import admin, messages
from django.db.models import Count, OuterRef, Subquery
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _, ngettext
from unfold.contrib.filters.admin import AutocompleteSelectFilter

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..models import LyricsReport
from .songs import LYRICS_SECTION
from ..models.lyrics_reports import forget_open_reports_count, open_reports_count

LYRICS_PREVIEW_LENGTH = 1500


def open_reports_badge(request):
    """Sidebar badge: how many reports wait, as the list shows by default.

    Unfold always draws the badge, so None would read "NONE"; 0 reads 0. Every admin page draws it: the
    count is cached (`open_reports_count`), so it costs most pages no query.
    """
    return str(open_reports_count())


class ResolvedFilter(admin.SimpleListFilter):
    """Shows only the reports still to check until "Resolved" or "All" is picked."""

    title = _('Status')
    parameter_name = 'status'
    RESOLVED, ALL = 'resolved', 'all'

    def lookups(self, request, model_admin):
        return [(self.RESOLVED, _('Resolved')), (self.ALL, _('All'))]

    def queryset(self, request, queryset):
        if self.value() is None:
            return queryset.filter(resolved=False)
        if self.value() == self.RESOLVED:
            return queryset.filter(resolved=True)
        return queryset

    def choices(self, changelist):
        yield {
            'selected': self.value() is None,
            'query_string': changelist.get_query_string(remove=[self.parameter_name]),
            'display': _('To check'),
        }
        for value, label in self.lookup_choices:
            yield {
                'selected': self.value() == value,
                'query_string': changelist.get_query_string({self.parameter_name: value}),
                'display': label,
            }


@admin.register(LyricsReport, site=superapp_admin_site)
class LyricsReportAdmin(SuperAppModelAdmin):
    """Where editors work through listeners' reports of wrong lyrics: the newest first, those still
    to check by default. A song's name opens its form, where its lyrics are fixed; then "Mark as
    resolved"."""

    ui_section = LYRICS_SECTION
    list_display = ['song_link', 'artist', 'reason', 'message_preview', 'station', 'lyrics_source',
                    'reports_of_song', 'platform', 'reported_at', 'resolved']
    list_filter = [ResolvedFilter, 'reason', 'platform', ('station', AutocompleteSelectFilter),
                   ('song', AutocompleteSelectFilter), 'reported_at']
    search_fields = ['song__name', 'song__artist__name', 'message', 'device_id']
    autocomplete_fields = ['song', 'station']
    date_hierarchy = 'reported_at'
    ordering = ['-reported_at']
    actions = ['mark_resolved', 'mark_open']
    fieldsets = [
        (None, {'fields': ['song', 'song_link', 'station', 'reason', 'message', 'resolved', 'resolved_at']}),
        (_('Lyrics now'), {'fields': ['lyrics_source', 'lyrics_display']}),
        (_('Sent from'), {'fields': ['platform', 'app_version', 'device_id', 'ip', 'created_at', 'reported_at']}),
    ]
    readonly_fields = ['song_link', 'lyrics_source', 'lyrics_display', 'resolved_at', 'platform', 'app_version',
                       'device_id', 'ip', 'created_at', 'reported_at']

    def has_add_permission(self, request):
        return False

    def get_queryset(self, request):
        reports = (LyricsReport.objects.filter(song=OuterRef('song')).order_by()
                   .values('song').annotate(count=Count('id')).values('count'))
        return (super().get_queryset(request).select_related('song__artist', 'station')
                .annotate(song_report_count=Coalesce(Subquery(reports), 0)))

    @admin.display(description=_('Song'), ordering='song__name')
    def song_link(self, obj):
        url = reverse('admin:radio_crestin_songs_change', args=[obj.song_id])
        return format_html('<a href="{}" title="{}">{}</a>', url, _('Open the song to fix its lyrics'), obj.song.name)

    @admin.display(description=_('Artist'), ordering='song__artist__name')
    def artist(self, obj):
        return obj.song.artist.name if obj.song.artist else '-'

    @admin.display(description=_('Message'))
    def message_preview(self, obj):
        return obj.message[:80] + '…' if len(obj.message) > 80 else (obj.message or '-')

    @admin.display(description=_('Lyrics source'))
    def lyrics_source(self, obj):
        return obj.song.get_lyrics_source_display() or '-'

    @admin.display(description=_('Reports of the song'), ordering='song_report_count')
    def reports_of_song(self, obj):
        return getattr(obj, 'song_report_count', '-')

    @admin.display(description=_('Lyrics'))
    def lyrics_display(self, obj):
        text = obj.song.synced_lyrics or obj.song.lyrics
        if not text.strip():
            return _('The song has no lyrics now.')
        if len(text) > LYRICS_PREVIEW_LENGTH:
            text = text[:LYRICS_PREVIEW_LENGTH] + '…'
        return format_html('<div style="white-space:pre-wrap;max-height:24rem;overflow:auto">{}</div>', text)

    def delete_queryset(self, request, queryset):
        # "Delete selected" deletes without each report's delete().
        super().delete_queryset(request, queryset)
        forget_open_reports_count()

    @admin.action(description=_('Mark as resolved'), permissions=['change'])
    def mark_resolved(self, request, queryset):
        count = queryset.filter(resolved=False).update(resolved=True, resolved_at=timezone.now())
        forget_open_reports_count()
        self.message_user(request, ngettext(
            '%d report marked as resolved.', '%d reports marked as resolved.', count) % count, messages.SUCCESS)

    @admin.action(description=_('Mark as to check'), permissions=['change'])
    def mark_open(self, request, queryset):
        count = queryset.filter(resolved=True).update(resolved=False, resolved_at=None)
        forget_open_reports_count()
        self.message_user(request, ngettext(
            '%d report to check again.', '%d reports to check again.', count) % count, messages.SUCCESS)
