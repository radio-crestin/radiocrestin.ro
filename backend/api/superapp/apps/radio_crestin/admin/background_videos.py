from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

from ..models import BackgroundVideo
from .background_images import BACKGROUNDS_SECTION


@admin.register(BackgroundVideo, site=superapp_admin_site)
class BackgroundVideoAdmin(SuperAppModelAdmin):
    """The TV apps' looping videos (the fireplace): disable one to take it out of every TV within an hour."""

    ui_section = BACKGROUNDS_SECTION
    list_display = ['preview', 'title', 'kind', 'order', 'has_sound', 'author', 'enabled', 'updated_at']
    list_display_links = ['preview', 'title']
    list_editable = ['order', 'enabled']
    list_filter = ['enabled', 'kind']
    search_fields = ['title', 'slug', 'author', 'video_url']
    readonly_fields = ['player', 'created_at', 'updated_at']
    fieldsets = [
        (None, {'fields': ['player', 'title', 'slug', 'kind', 'order', 'enabled']}),
        (_("Files"), {'fields': ['video_url', 'hls_url', 'qualities', 'poster_url', 'sound_url']}),
        (_("Credit"), {'fields': ['author', 'source_url', 'sound_source_url', 'license_note']}),
        (None, {'fields': ['created_at', 'updated_at']}),
    ]

    @admin.display(description=_("Poster"))
    def preview(self, obj):
        if not obj.poster_url:
            return '-'
        return format_html(
            '<img src="{}" style="width:120px;height:68px;object-fit:cover;border-radius:6px" alt="">',
            obj.poster_url,
        )

    @admin.display(description=_("Sound"), boolean=True)
    def has_sound(self, obj):
        return bool(obj.sound_url)

    @admin.display(description=_("Preview"))
    def player(self, obj):
        if not obj.pk:
            return '-'
        video = format_html(
            '<video src="{}" poster="{}" style="width:480px;max-width:100%;border-radius:8px" '
            'muted loop autoplay playsinline controls></video>',
            obj.video_url, obj.poster_url,
        )
        if not obj.sound_url:
            return video
        return format_html('{}<br><audio src="{}" controls loop style="margin-top:8px"></audio>',
                           video, obj.sound_url)
    player.ui_wide = True
