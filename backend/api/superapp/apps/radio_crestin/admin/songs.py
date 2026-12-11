"""The song catalogue: every song the stations sent (the catalogue is rebuilt from their metadata), each with its
artist and cover. Staff fix names, artists and covers: the list opens on the newest songs, with views for the ones
missing a cover or an artist and for the most played this week; a song's page shows its cover, where and when it was
played, its reviews and whether its cover is a station's placeholder."""
from datetime import timedelta

from django.contrib import admin
from django.db.models import Case, Count, IntegerField, Max, Q, Value, When
from django.db.models.functions import Coalesce
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailCard, DetailRow, QuickFilter
from superapp.apps.admin_portal.ui.record import DetailSection, TableModule, TableRow, related_link, time_html

from ..models import SongThumbnailChecks, Songs, StationsNowPlaying, StationsNowPlayingHistory
from ..services import AutocompleteService
from .picture_cells import picture, picture_name

PLAYS_DAYS = 7
MOST_PLAYED = 'most-played'
RECENT_PLAYS = 5
# History rows read to find the last five plays: listener-count changes repeat a play's row.
RECENT_ROWS_READ = 60
SOURCE_LABELS = {True: '', False: 'info'}
# The music catalogue, one section in the sidebar ("Music"): its lists as tabs.
MUSIC_SECTION = (_('Music'), ('radio_crestin.songs', 'radio_crestin.artists', 'radio_crestin.songthumbnailchecks'))


def without_cover_q():
    return Q(thumbnail_url__isnull=True) | Q(thumbnail_url='')


def recent_q():
    return Q(created_at__gte=timezone.now() - timedelta(days=PLAYS_DAYS))


def plays_since():
    return timezone.now() - timedelta(days=PLAYS_DAYS)


def play_start(prefix=''):
    """When a history row's song started: listener-count rows repeat it, so distinct starts are distinct plays."""
    return Coalesce(f'{prefix}song_started_at', f'{prefix}timestamp')


def ranked(queryset, ids):
    """The rows of `ids`, in that order (a search's relevance)."""
    order = Case(*[When(pk=pk, then=Value(index)) for index, pk in enumerate(ids)], output_field=IntegerField())
    return queryset.filter(pk__in=ids).order_by(order)


def recent_plays_module(model_admin, request, history, more, *, with_song=False):
    """A song's or an artist's last plays as a compact table (station, the song on an artist's page, when,
    listeners), one row per play; "N results" counts the history rows its link lists."""
    rows, seen = [], set()
    for row in history.select_related('station', 'song')[:RECENT_ROWS_READ]:
        key = (row.station_id, row.song_id, row.song_start)
        if key in seen:
            continue
        seen.add(key)
        song = [row.song.name if row.song else '—'] if with_song else []
        rows.append(TableRow(
            [row.station.title, *song, time_html(row.song_start), row.listeners or '—'],
            href=related_link(model_admin, request, row),
        ))
        if len(rows) == RECENT_PLAYS:
            break
    columns = [_('Station'), *([_('Song')] if with_song else []), _('Started'), _('Listeners')]
    module = TableModule(
        key='recent-plays', title=_('Recent plays'), columns=columns,
        numeric=[False] * (len(columns) - 1) + [True],
        rows=rows, count=history.count() if rows else 0, more=more, empty=_('No recent plays'),
    )
    return DetailCard(render_to_string('ui/record/table_module.html', {'module': module}, request=request))


@admin.register(Songs, site=superapp_admin_site)
class SongsAdmin(SuperAppModelAdmin):
    list_display = ['song_cell', 'artist_link', 'source_badge', 'created_at']
    list_filter = ['dirty_metadata', 'created_at', 'updated_at', 'artist']
    search_fields = ['name', 'artist__name']
    autocomplete_fields = ['artist']
    readonly_fields = ['cover_preview', 'thumbnail_url', 'created_at', 'updated_at']
    fieldsets = (
        (_('Song'), {'fields': ('name', 'artist', 'dirty_metadata')}),
        (_('Cover'), {'fields': ('cover_preview', 'thumbnail', 'thumbnail_url')}),
        # The rail's Details shows them.
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_quick_filters = (
        QuickFilter('no-cover', _('Without cover'), q=without_cover_q),
        QuickFilter('no-artist', _('Without artist'), q=Q(artist__isnull=True)),
        QuickFilter('recent', _('Recently added'), q=recent_q),
        QuickFilter(MOST_PLAYED, _('Most played'), q=Q(plays__gt=0)),
        QuickFilter('by-hand', _('Added by hand'), q=Q(dirty_metadata=False), more=True),
    )
    ui_empty_text = _('Songs appear here when a station plays them.')
    ui_section = MUSIC_SECTION
    ui_related = (
        ('reviews', {'columns': ('stars_display', 'message_preview', 'station', 'created_at'), 'add': False}),
    )
    ui_create_description = _('A song with its artist and cover')

    # Optimization for large datasets
    list_per_page = 25
    # Newest first through the primary key. Meta.ordering (artist, name) joined and
    # sorted every song by artist name: 390 ms on 226k songs.
    ordering = ('-id',)
    list_max_show_all = 100
    show_full_result_count = False
    list_select_related = ['artist']

    # ---------------------------------------------------------------- list
    @staticmethod
    def _most_played(request):
        return request.GET.get('view') == MOST_PLAYED

    def get_queryset(self, request):
        if not self._most_played(request):
            return super().get_queryset(request).select_related('artist')
        # Only this view counts plays: the other lists stay one plain query. Its order (by plays) can only apply
        # once the count is there, so the base queryset takes the plain one.
        request._songs_base_order = True
        try:
            queryset = super().get_queryset(request)
        finally:
            del request._songs_base_order
        return queryset.select_related('artist').annotate(plays=Count(
            play_start('played_history__'), distinct=True, filter=Q(played_history__timestamp__gte=plays_since())))

    def get_ordering(self, request):
        if self._most_played(request) and not getattr(request, '_songs_base_order', False):
            return ('-plays', '-id')
        return super().get_ordering(request)

    def get_list_display(self, request):
        shown = list(super().get_list_display(request))
        if self._most_played(request):
            shown.insert(2, 'plays_cell')
        return shown

    def get_ui_search_placeholder(self, request):
        return _('Search by song or artist')

    @display(description=_('Song'), ordering='name')
    def song_cell(self, obj):
        return picture_name(obj.thumbnail_url, obj.name)

    @display(description=_('Artist'), ordering='artist__name')
    def artist_link(self, obj):
        if obj.artist:
            url = reverse('admin:radio_crestin_artists_change', args=[obj.artist.pk])
            return format_html('<a class="el-link" href="{}">{}</a>', url, obj.artist.name)
        return None

    @display(description=_('Source'), ordering='dirty_metadata', label=SOURCE_LABELS)
    def source_badge(self, obj):
        return obj.dirty_metadata, _('Scraped') if obj.dirty_metadata else _('Added by hand')

    @display(description=_('Plays (7 days)'), ordering='plays')
    def plays_cell(self, obj):
        return getattr(obj, 'plays', 0)

    @display(description=_('Picture'))
    def cover_preview(self, obj):
        return picture(obj.thumbnail_url, obj.name, square=True) if obj and obj.thumbnail_url else ''
    cover_preview.ui_wide = True

    def get_search_results(self, request, queryset, search_term):
        """The trigram search (AutocompleteService), best matches first unless a column is sorted."""
        if not search_term or len(search_term.strip()) < 2:
            return queryset, False
        found = AutocompleteService.search_songs(search_term.strip(), limit=100, include_artist=True)
        ids = [song.id for song in found]
        if not ids:
            return queryset.none(), False
        if 'o' in request.GET:
            return queryset.filter(pk__in=ids), False
        return ranked(queryset, ids), False

    # ---------------------------------------------------------------- record page
    def get_ui_detail_title(self, request, obj):
        return obj.name

    def get_ui_detail_facts(self, request, obj):
        if not obj.artist_id:
            return [DetailRow(_('Artist'), _('No artist'))]
        return [DetailRow(_('Artist'), obj.artist.name,
                          href=reverse('admin:radio_crestin_artists_change', args=[obj.artist_id]))]

    def _plays(self, obj):
        """This week's plays and the last one (two queries, read once per page)."""
        cached = obj.__dict__.get('_admin_plays')
        if cached is None:
            history = StationsNowPlayingHistory.objects.filter(song=obj)
            week = history.filter(timestamp__gte=plays_since()).aggregate(
                plays=Count(play_start(), distinct=True), stations=Count('station', distinct=True),
                last=Max('timestamp'))
            cached = obj.__dict__['_admin_plays'] = week
        return cached

    def get_ui_key_facts(self, request, obj):
        plays = self._plays(obj)
        return [
            DetailRow(_('Plays (7 days)'), plays['plays']),
            DetailRow(_('Stations (7 days)'), plays['stations']),
            DetailRow(_('Last played'), time_html(plays['last']) if plays['last'] else None),
            DetailRow(_('Added'), time_html(obj.created_at)),
        ]

    def get_ui_detail_sections(self, request, obj):
        sections = []
        playing = list(StationsNowPlaying.objects.filter(song=obj).select_related('station')[:10])
        if playing:
            sections.append(DetailSection(str(_('Playing now on')), [
                DetailRow(_('Station'), now.station.title, href=related_link(self, request, now.station))
                for now in playing
            ]))
        if obj.thumbnail_url:
            check = SongThumbnailChecks.objects.filter(url=obj.thumbnail_url).first()
            if check is None:
                verdict = _('Not checked yet')
            else:
                verdict = _('A station or site logo, not the cover') if check.is_placeholder else _('The song’s cover')
            sections.append(DetailSection(str(_('Cover check')), [
                DetailRow(_('Result'), verdict, href=related_link(self, request, check) if check else ''),
            ]))
        return sections

    def get_ui_cards(self, request, obj):
        history = StationsNowPlayingHistory.objects.filter(song=obj).order_by('-timestamp')
        more = reverse('admin:radio_crestin_stationsnowplayinghistory_changelist') + f'?song__id__exact={obj.pk}'
        return [recent_plays_module(self, request, history, more)]
