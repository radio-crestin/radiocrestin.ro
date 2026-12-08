from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..models import SongThumbnailChecks
from ..utils.cdn_proxy import proxy_image_url


@admin.register(SongThumbnailChecks, site=superapp_admin_site)
class SongThumbnailChecksAdmin(SuperAppModelAdmin):
    """Read-only: rows are written by the copy_thumbnail task.
    Deleting a row makes the URL be checked and copied again."""

    list_display = ['url', 'thumbnail_preview', 'is_placeholder', 'has_copy', 'created_at']
    list_filter = ['is_placeholder', 'created_at']
    search_fields = ['url', 'sha256', 'copy_url']
    readonly_fields = ['url', 'thumbnail_preview', 'is_placeholder', 'copy_url', 'width', 'height',
                       'source_bytes', 'copy_bytes', 'sha256', 'created_at', 'updated_at']
    fields = readonly_fields
    list_per_page = 50
    show_full_result_count = False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(boolean=True, description=_("Copied"))
    def has_copy(self, obj):
        return bool(obj.copy_url)

    @admin.display(description=_("Preview"))
    def thumbnail_preview(self, obj):
        return format_html(
            '<img src="{}" width="50" height="50" style="object-fit: cover; border-radius: 4px;" />',
            proxy_image_url(obj.copy_url, width=100, format="webp") if obj.copy_url else obj.url,
        )
