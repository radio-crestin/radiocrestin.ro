from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from ..models import SongTerm
from .songs import LYRICS_SECTION


@admin.register(SongTerm, site=superapp_admin_site)
class SongTermAdmin(SuperAppModelAdmin):
    """The words the lyrics worker's AI describes songs with, and how many songs each describes, counted each
    hour (services/song_terms.py). Read-only: the AI names them; a word enough songs share is established."""
    ui_section = LYRICS_SECTION
    list_display = ['name', 'kind', 'songs', 'is_established', 'updated_at']
    list_filter = ['kind']
    search_fields = ['name']
    ordering = ('kind', '-songs', 'name')
    list_per_page = 100
    fields = ['kind', 'name', 'songs', 'updated_at']
    readonly_fields = fields

    @admin.display(description=_("Established"), boolean=True, ordering='songs')
    def is_established(self, obj):
        return obj.established

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
