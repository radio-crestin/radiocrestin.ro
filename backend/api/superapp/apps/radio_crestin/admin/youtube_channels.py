from urllib.parse import quote

from django.contrib import admin
from django.db.models import Count
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..models import YoutubeChannel
from ..services import on_demand, song_recordings
from .on_demand_actions import OnDemandActionsMixin


@admin.register(YoutubeChannel, site=superapp_admin_site)
class YoutubeChannelAdmin(OnDemandActionsMixin, SuperAppModelAdmin):
    """The channels whose uploads are our songs' recordings, with how many: who to ask before
    offering their songs on demand."""
    list_display = ['title', 'channel_link', 'recording_count', 'on_demand', 'updated_at']
    list_filter = ['on_demand']
    search_fields = ['title', 'handle', 'channel_id']
    readonly_fields = ['channel_id', 'channel_link', 'thumbnail_preview', 'recording_count', 'created_at', 'updated_at']
    fields = ['title', 'handle', 'channel_id', 'channel_link', 'thumbnail_preview', 'recording_count',
              'on_demand', 'on_demand_note', 'created_at', 'updated_at']
    actions = OnDemandActionsMixin.on_demand_actions
    list_per_page = 50
    show_full_result_count = False

    def songs_of(self, queryset):
        return on_demand.songs_of_channels(queryset)

    def get_queryset(self, request):
        # Counted before sorting: the admin's own queryset sorts by `recordings_count` before it exists.
        channels = self.model._default_manager.annotate(recordings_count=Count('recordings'))
        return channels.order_by(*self.get_ordering(request))

    def get_ordering(self, request):
        return ('-recordings_count', 'title')

    @admin.display(description=_("Recordings"), ordering='recordings_count')
    def recording_count(self, obj):
        return getattr(obj, 'recordings_count', None)

    @admin.display(description=_("On YouTube"))
    def channel_link(self, obj):
        url = f'https://www.youtube.com/channel/{quote(obj.channel_id, safe="")}'
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', url, obj.handle or obj.channel_id)

    @admin.display(description=_("Picture"))
    def thumbnail_preview(self, obj):
        if not song_recordings.safe_url(obj.thumbnail_url, song_recordings.PICTURE_HOSTS):
            return '-'
        return format_html('<img src="{}" width="64" height="64" style="border-radius: 50%;" />', obj.thumbnail_url)

    def has_add_permission(self, request):
        # The lyrics worker adds channels as it finds songs.
        return False
