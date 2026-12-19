from django.contrib import admin
from django.db.models import Count
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

from ..models import ContentCategory


@admin.register(ContentCategory, site=superapp_admin_site)
class ContentCategoryAdmin(SuperAppModelAdmin):
    """The moods given to songs and to the TV background pictures; the apps match the two."""

    list_display = ['name', 'slug', 'description', 'song_count', 'picture_count', 'ordering']
    list_editable = ['ordering']
    search_fields = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}
    readonly_fields = ['created_at', 'updated_at']
    fields = ['name', 'slug', 'description', 'ordering', 'created_at', 'updated_at']

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            song_total=Count('songs', distinct=True),
            picture_total=Count('background_images', distinct=True),
        )

    @admin.display(description=_("Songs"), ordering='song_total')
    def song_count(self, obj):
        return obj.song_total

    @admin.display(description=_("Pictures"), ordering='picture_total')
    def picture_count(self, obj):
        return obj.picture_total
