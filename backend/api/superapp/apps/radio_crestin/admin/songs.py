from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from django.utils.html import format_html, format_html_join
from django.urls import reverse
from django.contrib.postgres.search import TrigramSimilarity
from django.db.models import Q
from unfold.contrib.filters.admin import AutocompleteSelectFilter

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..models import LyricsSource, Songs
from ..services import AutocompleteService, song_lyrics_versions, song_recordings
from .on_demand_actions import OnDemandActionsMixin


def _excerpt(version, length=120):
    text = (version.lyrics or version.synced_lyrics).strip()
    return text[:length] + ('…' if len(text) > length else '')


@admin.register(Songs, site=superapp_admin_site)
class SongsAdmin(OnDemandActionsMixin, SuperAppModelAdmin):
    list_display = ['name', 'artist_link', 'thumbnail_preview', 'has_lyrics', 'created_at']
    list_filter = ['dirty_metadata', 'has_lyrics', 'lyrics_source', 'lyrics_not_needed', 'categories',
                   'on_demand', 'on_demand_available',
                   'created_at', 'updated_at', ('artist', AutocompleteSelectFilter)]
    search_fields = ['name', 'artist__name']
    autocomplete_fields = ['artist', 'categories']
    readonly_fields = ['thumbnail_url', 'created_at', 'updated_at', 'thumbnail_preview',
                       'lyrics_source', 'lyrics_checked_at', 'lyrics_versions_table', 'on_demand_available',
                       'recording_link']
    fieldsets = (
        (None, {'fields': ['dirty_metadata', 'name', 'artist', 'categories', 'thumbnail', 'thumbnail_preview',
                           'thumbnail_url', 'created_at', 'updated_at']}),
        (_("Lyrics"), {
            'description': _("Shown in the apps from a button on the player. Synced lyrics follow the song line "
                             "by line; with only plain lyrics, listeners scroll through them. Lyrics typed here "
                             "are kept; without them the song shows the best source below."),
            'fields': ['lyrics', 'synced_lyrics', 'lyrics_not_needed', 'lyrics_source', 'lyrics_checked_at',
                       'lyrics_versions_table'],
        }),
        (_("Recording and music on demand"), {
            'description': _("Available on demand when the song, its artist or its YouTube channel approves "
                             "and none of them refuses."),
            'fields': ['recording_link', 'on_demand', 'on_demand_available'],
        }),
    )
    actions = [*OnDemandActionsMixin.on_demand_actions, 'transcribe_lyrics_again']

    # Optimization for large datasets
    list_per_page = 25
    # Newest first through the primary key. Meta.ordering (artist, name) joined and
    # sorted every song by artist name: 390 ms on 226k songs.
    ordering = ('-id',)
    list_max_show_all = 100
    show_full_result_count = False
    list_select_related = ['artist']

    def artist_link(self, obj):
        if obj.artist:
            url = reverse('admin:radio_crestin_artists_change', args=[obj.artist.pk])
            return format_html('<a href="{}">{}</a>', url, obj.artist.name)
        return _("No artist")
    artist_link.short_description = _("Artist")
    artist_link.admin_order_field = 'artist__name'

    def thumbnail_preview(self, obj):
        if obj.thumbnail_url:
            return format_html(
                '<img src="{}" width="50" height="50" style="object-fit: cover; border-radius: 4px;" />',
                obj.thumbnail_url
            )
        return _("No image")
    thumbnail_preview.short_description = _("Preview")

    def songs_of(self, queryset):
        return queryset

    @admin.display(description=_("Lyrics from each source (the song shows the best)"))
    def lyrics_versions_table(self, obj):
        versions = list(obj.lyrics_versions.all()) if obj.pk else []
        if not versions:
            return _("None yet")
        rows = format_html_join('', '<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>', (
            (version.get_source_display(), _excerpt(version),
             _("timed on the recording") if version.synced_to_recording else '-',
             {True: _("matches what is sung"), False: _("not what is sung"), None: '-'}[version.matches_audio])
            for version in versions))
        return format_html('<table>{}</table>', rows)

    @admin.display(description=_("Recording"))
    def recording_link(self, obj):
        recording = getattr(obj, 'recording', None) if obj.pk else None
        if recording is None:
            return _("Not processed by the lyrics worker yet")
        url = reverse('admin:radio_crestin_songrecording_change', args=[recording.pk])
        return format_html('<a href="{}">{}</a>', url, recording.youtube_title or recording.get_status_display())

    @admin.action(description=_("Transcribe the lyrics again (lyrics worker)"), permissions=['change'])
    def transcribe_lyrics_again(self, request, queryset):
        count = song_recordings.reprocess(queryset)
        self.message_user(request, _("%d songs will be transcribed again.") % count)

    def save_model(self, request, obj, form, change):
        # Lyrics edited here are ours: no source ever replaces them. Cleared, the song shows the
        # best source's again.
        edited = {'lyrics', 'synced_lyrics'} & set(form.changed_data)
        if edited:
            obj.lyrics_source = LyricsSource.MANUAL if (obj.lyrics.strip() or obj.synced_lyrics.strip()) else ''
            obj.synced_lyrics_on_recording = False
        super().save_model(request, obj, form, change)
        if edited and not obj.lyrics_source:
            song_lyrics_versions.choose(obj)

    def get_queryset(self, request):
        # Optimize queryset for performance
        return super().get_queryset(request).select_related('artist')

    def get_search_results(self, request, queryset, search_term):
        """
        Override search to use fast trigram-based search for better autocomplete performance
        """
        if not search_term or len(search_term.strip()) < 2:
            return queryset, False

        # Use the autocomplete service for fast trigram search
        search_results = AutocompleteService.search_songs(
            search_term.strip(), 
            limit=100,  # Higher limit for admin interface
            include_artist=True
        )
        
        # Convert QuerySet to list of IDs to maintain compatibility with admin interface
        result_ids = [song.id for song in search_results]
        
        if result_ids:
            # Preserve ordering from the autocomplete service
            queryset = queryset.filter(id__in=result_ids)
            # Apply manual ordering to match the search result order
            ordering = {id_: index for index, id_ in enumerate(result_ids)}
            queryset = sorted(queryset, key=lambda x: ordering.get(x.id, 999))
            return queryset, False
        else:
            return queryset.none(), False
