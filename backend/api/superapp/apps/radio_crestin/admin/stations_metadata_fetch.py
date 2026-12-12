"""A station's metadata scrapers: where its now playing is read from (a category of scraper on a URL), with how a
title splits into artist and song. A table on the station's page (Metadata), the highest priority first: a row opens
its form in the drawer, "+" adds one, the "…" deletes it. The list redirects there (ListOnStationPage)."""
from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow

from ..models import StationMetadataFetchCategories, StationsMetadataFetch
from . import station_display as show


# The scraper's fields as people say them (the model names them in Title Case).
FORM_LABELS = {
    'station_metadata_fetch_category': _("Scraper"),
    'dirty_metadata': _("Dirty metadata"),
    'split_character': _("Split character"),
    'station_name_regex': _("Station name regex"),
    'artist_regex': _("Artist regex"),
    'title_regex': _("Title regex"),
}


class ScraperFilter(admin.SimpleListFilter):
    """The kind of scraper, by name: the categories are code only and have no admin, so the theme's record filter
    (it searches through the related admin) can't offer them."""
    title = _("Scraper")
    parameter_name = 'station_metadata_fetch_category__id__exact'

    def lookups(self, request, model_admin):
        return list(StationMetadataFetchCategories.objects.order_by('slug').values_list('pk', 'slug'))

    def queryset(self, request, queryset):
        return queryset.filter(station_metadata_fetch_category_id=self.value()) if self.value() else queryset


@admin.register(StationsMetadataFetch, site=superapp_admin_site)
class StationsMetadataFetchAdmin(show.ListOnStationPage, show.SearchWords, SuperAppModelAdmin):
    formfield_overrides = show.ONE_LINE_TEXT
    ui_parent = 'station'
    ui_add_label = _("Add metadata scraper")
    ui_empty_text = _("A station's scrapers appear here once added from its page.")
    list_display = ['category_cell', 'station_cell', 'url_cell', 'priority', 'dirty_metadata', 'created_at']
    default_hidden_columns = ('created_at',)
    list_filter = [ScraperFilter,
                   show.titled(StationsMetadataFetch, 'dirty_metadata', _("Dirty metadata")), 'station', 'created_at']
    search_fields = ['station__title', 'url', 'station_metadata_fetch_category__slug']
    list_select_related = ['station', 'station_metadata_fetch_category']
    readonly_fields = ['created_at', 'updated_at']
    ordering = ['station__station_order', 'station__title', '-priority']

    fieldsets = (
        (_("Scraper"), {
            'fields': ('station', 'station_metadata_fetch_category', 'url', 'priority', 'dirty_metadata')
        }),
        (_("Artist and title"), {
            'fields': ('split_character', 'station_name_regex', 'artist_regex', 'title_regex'),
            'classes': ('collapse',),
            'description': _("How a title the scraper reads becomes an artist and a song."),
        }),
    )

    ui_search_words = _("station, URL or scraper")  # the search box and "No results"

    def get_form(self, request, obj=None, change=False, **kwargs):
        return show.relabel(super().get_form(request, obj, change=change, **kwargs), FORM_LABELS)

    @display(description=_("Scraper"), ordering='station_metadata_fetch_category__slug')
    def category_cell(self, obj):
        return obj.station_metadata_fetch_category.slug

    @display(description=_("Station"), ordering='station__title')
    def station_cell(self, obj):
        return show.station_named(obj.station)

    @display(description=_("URL"), ordering='url')
    def url_cell(self, obj):
        return obj.url

    def get_ui_detail_title(self, request, obj):
        return obj.station_metadata_fetch_category.slug

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_("URL"), obj.url, copy=True)]
