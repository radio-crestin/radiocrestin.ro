"""A station owner's "Songs": the songs its stations played over the 30 or 7 days that ended yesterday (the tabs; a
day is counted once it is over), each with its plays, its listeners on average while it played, and its verified
reviews on the owner's stations (how many, their average stars), sortable by each and searchable by title or artist;
"With reviews" and, for an owner of several, one station in the filters. A song's page: the same numbers, its plays on
each station and its latest reviews, leading to the partner's reviews list. Numbers: services/stats.py."""
import unfold.decorators
from django.contrib import admin
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.html import format_html
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailCard, DetailRow
from superapp.apps.admin_portal.ui.record import TableModule, TableRow, time_html
from superapp.apps.radio_crestin.admin.picture_cells import picture, picture_name
from superapp.apps.radio_crestin.admin.reviews import stars_text

from .. import access
from ..models import PartnerSong
from ..partner_admin import PartnerModelAdmin
from ..services import stats

PERIOD, STATION, REVIEWED = 'period', 'station', 'reviewed'
PERIODS = {'30': 30, '7': 7}
DEFAULT_PERIOD = '30'
MOST_PLAYED = ('-plays',)  # then the newest song first (the list's deterministic order)
# The partner's "Reviews" (admin/partner_reviews.py), filtered by ?song= and ?station=, and a review's page.
REVIEWS_LIST = 'admin:partners_partnerreview_changelist'
REVIEW_PAGE = 'admin:partners_partnerreview_change'
STATION_PAGE = 'admin:partners_partnerstation_change'


def reviews_url(song_id, station_id=None) -> str:
    """The partner's reviews of a song (on one station)."""
    params = {'song': song_id, **({'station': station_id} if station_id else {})}
    return f'{reverse(REVIEWS_LIST)}?{urlencode(params)}'


def period_days(request) -> int:
    return PERIODS.get(request.GET.get(PERIOD, DEFAULT_PERIOD), PERIODS[DEFAULT_PERIOD])


def chosen_stations(request):
    """The owner's stations, or the one the filter chose (none when it names another's: the list is empty)."""
    owned = stats.owned_stations(request)
    asked = request.GET.get(STATION)
    if not asked:
        return owned
    return [station for station in owned if str(station.pk) == asked]


class PeriodFilter(admin.SimpleListFilter):
    """The days counted (the admin's queryset reads them: services/stats.py songs_played)."""

    title = _('period')
    parameter_name = PERIOD

    def lookups(self, request, model_admin):
        return [('30', _('Last 30 days')), ('7', _('Last 7 days'))]

    def queryset(self, request, queryset):
        return queryset


class StationFilter(admin.SimpleListFilter):
    """One of the owner's stations (the admin's queryset counts only its plays and reviews)."""

    title = _('station')
    parameter_name = STATION

    def lookups(self, request, model_admin):
        return [(str(station.pk), station.title) for station in stats.owned_stations(request)]

    def queryset(self, request, queryset):
        return queryset


class ReviewedFilter(admin.SimpleListFilter):
    title = _('reviews')
    parameter_name = REVIEWED

    def lookups(self, request, model_admin):
        return [('yes', _('With reviews')), ('no', _('Without reviews'))]

    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.filter(reviews_count__gt=0)
        if self.value() == 'no':
            return queryset.filter(reviews_count=0)
        return queryset


@admin.register(PartnerSong, site=superapp_admin_site)
class PartnerSongAdmin(PartnerModelAdmin):
    list_display = ('song_cell', 'artist_cell', 'plays_cell', 'average_cell', 'reviews_cell', 'stars_cell')
    list_select_related = ('artist',)
    search_fields = ('name', 'artist__name')
    list_per_page = 25
    ui_views = (
        (_('Last 30 days'), {}),
        (_('Last 7 days'), {PERIOD: '7'}),
        (_('With reviews'), {REVIEWED: 'yes'}),
    )
    ui_summary = _('The songs your stations played, how many listened and what listeners said. A day is counted '
                   'once it is over.')
    ui_empty_text = _('Songs appear here the day after your stations play them, when we recognise the song.')
    ui_edit_action = False
    ui_row_menu = False
    fieldsets = ((_('Song'), {'fields': ('cover',)}),)  # its name and artist head the page
    readonly_fields = ('cover',)

    def has_module_permission(self, request):
        return access.is_station_owner(request) and super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return access.is_station_owner(request) and super().has_view_permission(request, obj)

    def get_fieldsets(self, request, obj=None):
        return self.fieldsets if obj is not None and obj.thumbnail_url else ()

    def get_list_filter(self, request):
        several = len(stats.owned_stations(request)) > 1
        return (PeriodFilter, *((StationFilter,) if several else ()), ReviewedFilter)

    def get_changelist(self, request, **kwargs):
        """The list's default order is MOST_PLAYED (the header marks "Plays"). Not `ordering`: the plays are counted
        in partner_queryset, after the admin's queryset would order by them."""
        base = super().get_changelist(request, **kwargs)
        return type('PartnerSongChangeList', (base,), {'_get_default_ordering': lambda self: list(MOST_PLAYED)})

    def partner_queryset(self, request, queryset):
        # No station (another's asked for): none, still with the columns the list sorts by.
        stations = chosen_stations(request)
        first, last = stats.song_period(period_days(request))
        found = stats.songs_played(queryset, [station.pk for station in stations], first, last)
        return found if stations else found.none()

    def get_ui_search_placeholder(self, request):
        return _('Search by song or artist')

    # ---------------------------------------------------------------- list
    @unfold.decorators.display(description=_('Song'), ordering='name')
    def song_cell(self, obj):
        return picture_name(obj.thumbnail_url, obj.name)

    @unfold.decorators.display(description=_('Artist'), ordering='artist__name')
    def artist_cell(self, obj):
        return obj.artist.name if obj.artist_id else None

    @unfold.decorators.display(description=_('Plays'), ordering='plays')
    def plays_cell(self, obj):
        return obj.plays

    @unfold.decorators.display(description=_('Average listeners'), ordering='average')
    def average_cell(self, obj):
        return stats.average_listeners(obj)

    @unfold.decorators.display(description=_('Reviews'), ordering='reviews_count')
    def reviews_cell(self, obj):
        if not obj.reviews_count:
            return 0
        return format_html('<a class="el-link" href="{}">{}</a>', reviews_url(obj.pk), obj.reviews_count)

    @unfold.decorators.display(description=_('Average stars'), ordering='stars_rank')
    def stars_cell(self, obj):
        return f'★ {obj.stars:.1f}' if obj.stars is not None else None

    # ---------------------------------------------------------------- record page
    @unfold.decorators.display(description=_('Cover'))
    def cover(self, obj):
        return picture(obj.thumbnail_url, obj.name, square=True)
    cover.ui_wide = True

    def get_ui_detail_title(self, request, obj):
        return obj.name

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('Artist'), obj.artist.name if obj.artist_id else _('No artist'))]

    def get_ui_key_facts(self, request, obj):
        return [
            DetailRow(_('Plays (30 days)'), obj.plays),
            DetailRow(_('Average listeners'), stats.average_listeners(obj)),
            DetailRow(_('Reviews'), obj.reviews_count),
            DetailRow(_('Average stars'), f'★ {obj.stars:.1f}' if obj.stars is not None else None),
        ]

    def get_ui_details(self, request, obj):
        return []

    def get_ui_cards(self, request, obj):
        stations = stats.owned_stations(request)
        first, last = stats.song_period(int(DEFAULT_PERIOD))
        per_station = stats.song_on_stations(obj.pk, stations, first, last)
        played = TableModule(
            key='plays-by-station', title=_('Plays by station (30 days)'),
            columns=[_('Station'), _('Plays'), _('Average listeners')], numeric=[False, True, True],
            rows=[TableRow([row.title, row.plays, row.average if row.average is not None else '—'],
                           href=reverse(STATION_PAGE, args=(row.station_id,))) for row in per_station],
            count=len(per_station), empty=_('No plays in the last 30 days'),
        )
        latest = stats.latest_reviews(obj.pk, stations)
        reviews = TableModule(
            key='latest-reviews', title=_('Latest reviews'),
            columns=[_('Stars'), _('Review'), _('Station'), _('Written')], numeric=[False, False, False, False],
            rows=[TableRow([stars_text(review.stars), review.message or '—', review.station,
                            time_html(review.created_at)], href=reverse(REVIEW_PAGE, args=(review.pk,)))
                  for review in latest],
            count=latest.total, more=reviews_url(obj.pk) if latest.total else '', empty=_('No reviews yet'),
        )
        return [DetailCard(render_to_string('ui/record/table_module.html', {'module': module}, request=request))
                for module in (played, reviews)]

