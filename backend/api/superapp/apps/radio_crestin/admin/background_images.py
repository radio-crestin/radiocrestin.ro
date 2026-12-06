from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

from ..models import BackgroundImage
from ..services.background_images import sized_url


@admin.register(BackgroundImage, site=superapp_admin_site)
class BackgroundImageAdmin(SuperAppModelAdmin):
    """The TV apps' background pictures: disable one to take it out of every TV within a day."""

    list_display = ['preview', 'description', 'time_of_day', 'photographer', 'enabled', 'updated_at']
    list_display_links = ['preview', 'description']
    list_editable = ['time_of_day', 'enabled']
    list_filter = ['enabled', 'time_of_day']
    search_fields = ['description', 'photographer', 'image_url']
    readonly_fields = ['large_preview', 'created_at', 'updated_at']
    fields = [
        'large_preview', 'image_url', 'description', 'time_of_day', 'photographer', 'source_url', 'enabled',
        'created_at', 'updated_at',
    ]

    @admin.display(description=_("Picture"))
    def preview(self, obj):
        return format_html(
            '<img src="{}" style="width:120px;height:68px;object-fit:cover;border-radius:6px" alt="">',
            sized_url(obj.image_url, 240),
        )

    @admin.display(description=_("Picture"))
    def large_preview(self, obj):
        if not obj.pk:
            return '-'
        return format_html(
            '<img src="{}" style="width:480px;max-width:100%;border-radius:8px" alt="">',
            sized_url(obj.image_url, 960),
        )
