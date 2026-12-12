"""Artists: the people and choirs the songs are by, each with a photo. The list shows how many songs each has; an
artist's page shows the photo, their songs and where those were played lately."""
from datetime import timedelta

from django.contrib import admin
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter
from superapp.apps.admin_portal.ui.record import time_html

from ..models import Artists, Songs, StationsNowPlayingHistory
from ..services import AutocompleteService, on_demand
from .picture_cells import picture, picture_name
from .on_demand_actions import OnDemandActionsMixin
from .songs import MUSIC_SECTION, PLAYS_DAYS, SOURCE_LABELS, play_start, plays_since, ranked, recent_plays_module


def without_photo_q():
    return Q(thumbnail_url__isnull=True) | Q(thumbnail_url='')


def recent_q():
    return Q(created_at__gte=timezone.now() - timedelta(days=PLAYS_DAYS))


def song_count():
    """Each shown artist's songs, counted per row by the songs' artist index (only the page's rows)."""
    songs = Songs.objects.filter(artist=OuterRef('pk')).order_by().values('artist').annotate(n=Count('pk')).values('n')
    return Subquery(songs, output_field=IntegerField())


@admin.register(Artists, site=superapp_admin_site)
class ArtistsAdmin(OnDemandActionsMixin, SuperAppModelAdmin):
    list_display = ['artist_cell', 'songs_cell', 'source_badge', 'on_demand', 'created_at']
    list_filter = ['dirty_metadata', 'on_demand', 'created_at', 'updated_at']
    search_fields = ['name']
    readonly_fields = ['photo_preview', 'thumbnail_url', 'created_at', 'updated_at']
    fieldsets = (
        (_('Artist'), {'fields': ('name', 'dirty_metadata', 'on_demand')}),
        (_('Photo'), {'fields': ('photo_preview', 'thumbnail', 'thumbnail_url')}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_quick_filters = (
        QuickFilter('no-photo', _('Without photo'), q=without_photo_q),
        QuickFilter('recent', _('Recently added'), q=recent_q),
        QuickFilter('by-hand', _('Added by hand'), q=Q(dirty_metadata=False), more=True),
    )
    ui_empty_text = _('Artists appear here with the first song a station plays by them.')
    ui_section = MUSIC_SECTION
    ui_related = (
        ('songs_set', {'columns': ('song_cell', 'source_badge', 'created_at'), 'title': _('Songs')}),
    )
    ui_create_description = _('A singer, band or choir, with a photo')
    actions = OnDemandActionsMixin.on_demand_actions

    def songs_of(self, queryset):
        return on_demand.songs_of_artists(queryset)

    # Optimization for large datasets
    list_per_page = 25
    list_max_show_all = 100
    show_full_result_count = False

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if request.resolver_match and request.resolver_match.url_name.endswith('_changelist'):
            queryset = queryset.annotate(song_total=song_count())
        return queryset

    def get_ui_search_placeholder(self, request):
        return _('Search by name')

    @display(description=_('Artist'), ordering='name')
    def artist_cell(self, obj):
        return picture_name(obj.thumbnail_url, obj.name, round=True, placeholder='user')

    @display(description=_('Songs'), ordering='song_total')
    def songs_cell(self, obj):
        return getattr(obj, 'song_total', None) or 0

    @display(description=_('Source'), ordering='dirty_metadata', label=SOURCE_LABELS)
    def source_badge(self, obj):
        return obj.dirty_metadata, _('Scraped') if obj.dirty_metadata else _('Added by hand')

    @display(description=_('Picture'))
    def photo_preview(self, obj):
        return picture(obj.thumbnail_url, obj.name, square=True) if obj and obj.thumbnail_url else ''
    photo_preview.ui_wide = True

    def get_search_results(self, request, queryset, search_term):
        """The trigram search (AutocompleteService), best matches first unless a column is sorted."""
        if not search_term or len(search_term.strip()) < 2:
            return queryset, False
        ids = [artist.id for artist in AutocompleteService.search_artists(search_term.strip(), limit=100)]
        if not ids:
            return queryset.none(), False
        if 'o' in request.GET:
            return queryset.filter(pk__in=ids), False
        return ranked(queryset, ids), False

    # ---------------------------------------------------------------- record page
    def get_ui_detail_title(self, request, obj):
        return obj.name

    def get_ui_detail_facts(self, request, obj):
        return []

    def _history(self, obj):
        return StationsNowPlayingHistory.objects.filter(song__artist=obj)

    def get_ui_key_facts(self, request, obj):
        week = self._history(obj).filter(timestamp__gte=plays_since()).aggregate(
            plays=Count(play_start(), distinct=True), stations=Count('station', distinct=True))
        return [
            DetailRow(_('Songs'), obj.songs_set.count()),
            DetailRow(_('Plays (7 days)'), week['plays']),
            DetailRow(_('Stations (7 days)'), week['stations']),
            DetailRow(_('Added'), time_html(obj.created_at)),
        ]

    def get_ui_cards(self, request, obj):
        # No link to the history list: it can't filter by a song's artist.
        history = self._history(obj).order_by('-timestamp')
        return [recent_plays_module(self, request, history, '', with_song=True)]
