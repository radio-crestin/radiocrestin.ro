"""The kinds of metadata scraper (shoutcast, icecast, radio.co, ...): each station's scrapers name one. A
category's page lists the scrapers that use it."""
from django.contrib import admin
from django.db.models import Count
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

from ..models import StationMetadataFetchCategories
from . import station_display as show


@admin.register(StationMetadataFetchCategories, site=superapp_admin_site)
class StationMetadataFetchCategoriesAdmin(SuperAppModelAdmin):
    formfield_overrides = show.ONE_LINE_TEXT
    ui_summary = _("The kinds of metadata scraper a station's scrapers use.")
    ui_add_label = _("Add category")
    list_display = ['slug', 'scraper_count', 'created_at', 'updated_at']
    list_filter = ['created_at', 'updated_at']
    search_fields = ['slug']
    readonly_fields = ['created_at', 'updated_at']
    fieldsets = (
        (_("Category"), {'fields': ('slug',)}),
    )
    ui_related = (
        ('station_metadata_fetches', {'title': _("Scrapers"), 'columns': ('station_cell', 'url_cell', 'priority')}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(scrapers=Count('station_metadata_fetches'))

    @display(description=_("Scrapers"), ordering='scrapers')
    def scraper_count(self, obj):
        return getattr(obj, 'scrapers', 0)
