from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.contrib.filters.admin import AutocompleteSelectFilter

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..models import SongVariant
from .songs import MUSIC_SECTION


@admin.register(SongVariant, site=superapp_admin_site)
class SongVariantAdmin(SuperAppModelAdmin):
    """Every spelling stations sent, with what was sent and which station sent it first: search the raw
    text to find what a station's parser gets wrong (services/song_names.py). Read-only."""
    ui_section = MUSIC_SECTION
    list_display = ['raw_text', 'song_link', 'station', 'source', 'created_at']
    list_filter = ['source', ('station', AutocompleteSelectFilter), 'created_at']
    search_fields = ['raw_title', 'raw_name', 'raw_artist', 'name', 'artist_name', 'key']
    list_select_related = ['song__artist', 'station']
    ordering = ('-id',)
    list_per_page = 50
    show_full_result_count = False
    fields = ['song_link', 'station', 'source', 'created_at', 'raw_title', 'raw_name', 'raw_artist', 'name',
              'artist_name', 'key', 'merged_song_id']
    readonly_fields = fields

    @admin.display(description=_("Sent"))
    def raw_text(self, obj):
        return obj.raw_title or ' - '.join(part for part in (obj.raw_artist, obj.raw_name) if part) or str(obj)

    @admin.display(description=_("Song"), ordering='song__name')
    def song_link(self, obj):
        url = reverse('admin:radio_crestin_songs_change', args=[obj.song_id])
        return format_html('<a href="{}">{}</a>', url, obj.song)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
