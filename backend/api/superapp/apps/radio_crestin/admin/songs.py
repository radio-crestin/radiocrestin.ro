"""The song catalogue: every song the stations sent (the catalogue is rebuilt from their metadata), each with its
artist and cover. Staff fix names, artists and covers: the list opens on the newest songs, with views for the ones
missing a cover or an artist and for the most played this week; a song's page shows its cover, where and when it was
played, its reviews and whether its cover is a station's placeholder, and its lyrics (from each source), the spellings
stations sent, its recording and whether it plays on demand."""
from datetime import timedelta

from django.contrib import admin
from django.db.models import Case, Count, IntegerField, Max, Q, Value, When
from django.db.models.functions import Coalesce
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailCard, DetailRow, QuickFilter
from superapp.apps.admin_portal.ui.record import DetailSection, TableModule, TableRow, related_link, time_html

from ..models import (
    LyricsSource, SongThumbnailChecks, Songs, SongVariantSource, StationsNowPlaying, StationsNowPlayingHistory,
)
from ..services import AutocompleteService, song_lyrics_versions, song_recordings, song_variants
from .on_demand_actions import OnDemandActionsMixin
from .picture_cells import picture, picture_name

PLAYS_DAYS = 7
MOST_PLAYED = 'most-played'
RECENT_PLAYS = 5
# History rows read to find the last five plays: listener-count changes repeat a play's row.
RECENT_ROWS_READ = 60
SOURCE_LABELS = {True: '', False: 'info'}
# The music catalogue, one section in the sidebar ("Music"): its lists as tabs; the spellings stations sent too.
MUSIC_SECTION = (_('Music'), ('radio_crestin.songs', 'radio_crestin.artists', 'radio_crestin.songthumbnailchecks',
                              'radio_crestin.songvariant'))
# Lyrics, a page under Music: listeners' reports, the songs still without, the lyrics worker's recordings and the
# words its AI describes songs with.
LYRICS_SECTION = (_('Lyrics'), ('radio_crestin.lyricsreport', 'radio_crestin.songwithoutlyrics',
                                'radio_crestin.songrecording', 'radio_crestin.songterm'))


def _excerpt(version, length=120):
    text = (version.lyrics or version.synced_lyrics).strip()
    return text[:length] + ('…' if len(text) > length else '')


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
class SongsAdmin(OnDemandActionsMixin, SuperAppModelAdmin):
    list_display = ['song_cell', 'artist_link', 'source_badge', 'has_lyrics', 'duration_seconds', 'created_at']
    default_hidden_columns = ('duration_seconds',)
    list_filter = ['not_a_song', 'dirty_metadata', 'has_lyrics', 'lyrics_source', 'lyrics_not_needed', 'categories',
                   'on_demand', 'on_demand_available', 'created_at', 'updated_at', 'artist']
    search_fields = ['name', 'artist__name']
    autocomplete_fields = ['artist', 'categories']
    readonly_fields = ['cover_preview', 'thumbnail_url', 'created_at', 'updated_at',
                       'lyrics_source', 'lyrics_checked_at', 'lyrics_versions_table', 'on_demand_available',
                       'recording_link', 'variants_table', 'resurse_crestine_link']
    fieldsets = (
        (_('Song'), {'fields': ('name', 'artist', 'categories', 'dirty_metadata')}),
        (_('Cover'), {'fields': ('cover_preview', 'thumbnail', 'thumbnail_url')}),
        (_("Lyrics"), {
            'description': _("Shown in the apps from a button on the player. Synced lyrics follow the song line "
                             "by line; with only plain lyrics, listeners scroll through them. Lyrics typed here "
                             "are kept; without them the song shows the best source below."),
            'fields': ('lyrics', 'synced_lyrics', 'not_a_song', 'lyrics_not_needed', 'lyrics_source',
                       'lyrics_checked_at', 'lyrics_versions_table', 'resurse_crestine_link'),
        }),
        (_("Audio and links"), {
            'description': _("The song as its makers publish it: their audio file and where it is listened to. "
                             "The YouTube link here goes to the apps instead of the recording the worker found."),
            'fields': ('audio', 'duration_seconds', 'youtube_url', 'spotify_url', 'apple_music_url'),
        }),
        (_("How stations write it"), {
            'description': _("Every spelling stations sent that is this song, with what was sent and the station "
                             "that sent it first. A new spelling with the same words finds this song."),
            'fields': ('variants_table',),
        }),
        (_("Recording and music on demand"), {
            'description': _("Available on demand when the song, its artist or its YouTube channel approves "
                             "and none of them refuses."),
            'fields': ('recording_link', 'on_demand', 'on_demand_available'),
        }),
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
    actions = [*OnDemandActionsMixin.on_demand_actions, 'transcribe_lyrics_again']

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

    def songs_of(self, queryset):
        return queryset

    def save_model(self, request, obj, form, change):
        """Lyrics edited here are ours: no source ever replaces them (cleared, the song shows the best source's again).
        A song renamed here keeps its old spelling: stations still sending it find the song."""
        before = Songs.objects.filter(pk=obj.pk).select_related('artist').first() if change else None
        edited = {'lyrics', 'synced_lyrics'} & set(form.changed_data)
        if edited:
            obj.lyrics_source = LyricsSource.MANUAL if (obj.lyrics.strip() or obj.synced_lyrics.strip()) else ''
            obj.synced_lyrics_on_recording = False
            obj.lyrics_sections = []        # named on other lines
        super().save_model(request, obj, form, change)
        if edited and not obj.lyrics_source:
            song_lyrics_versions.choose(obj)
        sent = song_variants.Sent(source=SongVariantSource.EDITOR)
        if before is not None:
            song_variants.remember(obj, before.name, before.artist.name if before.artist else None, sent)
        song_variants.remember(obj, obj.name, obj.artist.name if obj.artist else None, sent)

    @admin.display(description=_("Spellings"))
    def variants_table(self, obj):
        variants = obj.variants.select_related('station').order_by('created_at')[:50]
        if not variants:
            return '-'
        rows = ((variant.created_at.strftime('%Y-%m-%d %H:%M'), variant.station.title if variant.station else '-',
                 variant.get_source_display(), variant.raw_title or '-', variant.raw_name or variant.name,
                 variant.raw_artist or variant.artist_name or '-') for variant in variants)
        return format_html(
            '<table><tr><th>{}</th><th>{}</th><th>{}</th><th>{}</th><th>{}</th><th>{}</th></tr>{}</table>',
            _("First seen"), _("Station"), _("Found by"), _("Raw title"), _("Title as sent"), _("Artist as sent"),
            format_html_join('', '<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>', rows))

    @admin.display(description=_("Lyrics from each source (the song shows the best)"))
    def lyrics_versions_table(self, obj):
        versions = list(obj.lyrics_versions.all()) if obj.pk else []
        if not versions:
            return _("None yet")
        rows = format_html_join('', '<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>', (
            (version.get_source_display(), _excerpt(version),
             _("timed on the recording") if version.synced_to_recording else '-',
             {True: _("matches what is sung"), False: _("not what is sung"), None: '-'}[version.matches_audio],
             ', '.join(f"{part['kind']} {part['first']}-{part['last']}" for part in version.sections) or '-')
            for version in versions))
        return format_html('<table>{}</table>', rows)

    @admin.display(description=_("Resurse Creștine page"))
    def resurse_crestine_link(self, obj):
        if not obj.resurse_crestine_url:
            return _("Not found there")
        return format_html('<a class="el-link" href="{}" target="_blank" rel="noopener">{}</a>',
                           obj.resurse_crestine_url, obj.resurse_crestine_url)

    @admin.display(description=_("Recording"))
    def recording_link(self, obj):
        recording = getattr(obj, 'recording', None) if obj.pk else None
        if recording is None:
            return _("Not processed by the lyrics worker yet")
        url = reverse('admin:radio_crestin_songrecording_change', args=[recording.pk])
        return format_html('<a class="el-link" href="{}">{}</a>', url,
                           recording.youtube_title or recording.get_status_display())

    @admin.action(description=_("Transcribe the lyrics again (lyrics worker)"), permissions=['change'])
    def transcribe_lyrics_again(self, request, queryset):
        count = song_recordings.reprocess(queryset)
        self.message_user(request, _("%d songs will be transcribed again.") % count)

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
        return [recent_plays_module(self, request, history, '')]  # the history has no list of its own
