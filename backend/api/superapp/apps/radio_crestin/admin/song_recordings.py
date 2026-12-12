from urllib.parse import quote

from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _, ngettext

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..models import RecordingStatus, SongRecording
from ..services import song_recordings
from .songs import LYRICS_SECTION


@admin.register(SongRecording, site=superapp_admin_site)
class SongRecordingAdmin(SuperAppModelAdmin):
    """What the lyrics worker did with each song: the YouTube video it matched, its files, and
    where it is in the queue. Read-only, but for sending songs back to the worker."""
    ui_section = LYRICS_SECTION
    list_display = ['song_link', 'status', 'youtube_link', 'channel', 'match_confidence', 'attempts', 'processed_at']
    list_filter = ['status', 'youtube_kind', 'reprocess', 'channel__on_demand']
    search_fields = ['song__name', 'song__artist__name', 'youtube_title', 'youtube_video_id']
    list_select_related = ['song__artist', 'channel']
    autocomplete_fields = ['song', 'channel']
    actions = ['process_again', 'transcribe_again']
    ordering = ('-updated_at',)
    list_per_page = 50
    show_full_result_count = False
    fieldsets = (
        (None, {'fields': ['song_link', 'status', 'error', 'priority', 'reprocess', 'attempts', 'refusals',
                           'leased_by', 'leased_until', 'processed_at']}),
        (_("YouTube"), {'fields': ['youtube_link', 'youtube_kind', 'youtube_title', 'channel', 'duration_seconds',
                                   'match_confidence', 'match_reason']}),
        (_("What the song is like"), {'fields': ['details_table']}),
        (_("Files"), {'fields': ['audio_player', 'cover_preview', 'fingerprint_length', 'fingerprint_indexed_at',
                                    'lrclib_published_at']}),
    )

    def get_readonly_fields(self, request, obj=None):
        return [field for fieldset in self.fieldsets for field in fieldset[1]['fields'] if field != 'reprocess']

    @admin.display(description=_("Song"), ordering='song__name')
    def song_link(self, obj):
        url = reverse('admin:radio_crestin_songs_change', args=[obj.song_id])
        return format_html('<a href="{}">{}</a>', url, obj.song)

    @admin.display(description=_("On YouTube"))
    def youtube_link(self, obj):
        if not obj.youtube_video_id:
            return '-'
        url = f'https://www.youtube.com/watch?v={quote(obj.youtube_video_id, safe="")}'
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', url,
                           obj.youtube_title or obj.youtube_video_id)

    @admin.display(description=_("As the AI heard it"))
    def details_table(self, obj):
        if not obj.details:
            return '-'
        rows = ((name, ', '.join(map(str, value)) if isinstance(value, list) else value)
                for name, value in obj.details.items() if value not in ('', [], None))
        return format_html('<table>{}</table>', format_html_join(
            '', '<tr><th style="text-align: left; padding-right: 1em;">{}</th><td>{}</td></tr>', rows))

    @admin.display(description=_("Audio"))
    def audio_player(self, obj):
        if not obj.audio:
            return '-'
        return format_html('<audio controls preload="none" src="{}"></audio>', obj.audio.url)

    @admin.display(description=_("Cover"))
    def cover_preview(self, obj):
        if not obj.cover:
            return '-'
        return format_html('<img src="{}" width="160" style="border-radius: 4px;" />', obj.cover.url)

    @admin.display(description=_("Fingerprint (s)"))
    def fingerprint_length(self, obj):
        if not obj.fingerprint or not obj.fingerprint_item_seconds:
            return '-'
        return round(len(obj.fingerprint) / 4 * obj.fingerprint_item_seconds)

    @admin.action(description=_("Process again (search YouTube anew)"), permissions=['change'])
    def process_again(self, request, queryset):
        count = queryset.update(status=RecordingStatus.PENDING, attempts=0, refusals=0, leased_by='',
                                 leased_until=None)
        self.message_user(request, ngettext("%d song sent back to the worker.", "%d songs sent back to the worker.",
                                            count) % count, messages.SUCCESS)

    @admin.action(description=_("Transcribe the lyrics again"), permissions=['change'])
    def transcribe_again(self, request, queryset):
        count = song_recordings.reprocess(song.song for song in queryset.select_related('song'))
        self.message_user(request, ngettext("%d song will be transcribed again.", "%d songs will be transcribed again.",
                                            count) % count, messages.SUCCESS)

    def has_add_permission(self, request):
        return False
