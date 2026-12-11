"""The portal's "Statistici": a station owner's listeners (now, per day, per hour of the day, per station) and the
songs its stations played, with their reviews (services/stats.py). Only its own stations: another station is a 404,
and a music producer has no such pages. `?station=<id>` narrows to one station, `?days=7|30` picks the period."""
from urllib.parse import urlencode

from django.http import Http404
from django.urls import NoReverseMatch, reverse

from superapp.apps.admin_portal.components.charts import Format, Series
from superapp.apps.radio_crestin.models import AgreementKind, Stations
from superapp.apps.radio_crestin.services import agreements as rc

from ..components import PortalBarChart
from ..services import stats
from ..templatetags.partners import ro_short_day
from .base import PartnerView

CHART_HEIGHT = 200
PERIOD_NAMES = {7: '7 zile', 30: '30 de zile'}
SORT_NAMES = (('plays', 'Cele mai difuzate'), ('rating', 'Cele mai apreciate'), ('reviews', 'Cele mai recenzate'))
LONGEST_SEARCH = 100


def reviews_url() -> str:
    """The portal's reviews page (the partners:reviews URL), when there is one."""
    try:
        return reverse('partners:reviews')
    except NoReverseMatch:
        return ''


def with_query(url: str, **params) -> str:
    kept = {name: value for name, value in params.items() if value not in ('', None)}
    return f'{url}?{urlencode(kept)}' if kept else url


class StatsPage(PartnerView):
    """What both pages share: the owner's stations, the one chosen (all when none), the period, the links between
    them that keep the choice."""

    url_name = ''

    def get(self, request):
        if self.agreement.kind != AgreementKind.STATION or not self.agreement.owner_id:
            raise Http404
        self.owned = rc.stations_of(self.agreement)
        self.chosen = self.chosen_station(request.GET.get('station'))
        self.stations = [self.chosen] if self.chosen else self.owned
        self.days = stats.days_from(request.GET.get('days'))
        return self.render(self.template, {**self.shared(), **self.page()})

    def chosen_station(self, value) -> Stations | None:
        if not value:
            return self.owned[0] if len(self.owned) == 1 else None
        station = next((station for station in self.owned if str(station.pk) == value), None)
        if station is None:
            raise Http404
        return station

    def link(self, name: str, **params) -> str:
        station = self.chosen.pk if self.chosen and len(self.owned) > 1 else ''
        return with_query(reverse(f'partners:{name}'), station=station, **{'days': self.days, **params})

    def kept_params(self) -> dict:
        """What the period links keep besides the station (the songs' search and order)."""
        return {}

    def shared(self) -> dict:
        return {
            'owned': self.owned,
            'several': len(self.owned) > 1,
            'chosen': self.chosen,
            'stations': self.stations,
            'days': self.days,
            'period_name': PERIOD_NAMES[self.days],
            'tabs': [('Ascultători', self.link('stats'), self.url_name == 'stats'),
                     ('Melodii', self.link('songs'), self.url_name == 'songs')],
            'period_links': [(PERIOD_NAMES[days], self.link(self.url_name, days=days, **self.kept_params()),
                              days == self.days) for days in stats.PERIODS],
            'form_url': reverse(f'partners:{self.url_name}'),
        }

    def page(self) -> dict:
        raise NotImplementedError


class StatsView(StatsPage):
    url_name = 'stats'
    template = 'partners/stats.html'

    def page(self) -> dict:
        if not self.stations:
            return {}
        owner_id = self.agreement.owner_id
        now = stats.listening_now(owner_id, self.stations)
        audience = stats.audience(owner_id, self.stations, self.days)
        counted = audience.has_counts
        return {
            'now': stats.total(now.values()),
            'audience': audience,
            'peak': audience.stations.get(self.chosen.pk) if self.chosen else None,
            'rows': self.station_rows(now, audience) if len(self.stations) > 1 else [],
            'day_chart': self.day_chart(audience) if counted else None,
            'hour_chart': self.hour_chart(audience) if counted else None,
            'songs_url': self.link('songs'),
        }

    def station_rows(self, now, audience) -> list[dict]:
        return [{'station': station, 'now': now.get(station.pk), 'audience': audience.stations.get(station.pk),
                 'url': with_query(reverse('partners:stats'), station=station.pk, days=self.days)}
                for station in self.stations]

    def day_chart(self, audience) -> PortalBarChart:
        days = audience.days
        categories = [ro_short_day(day.day) for day in days]
        series = [Series('Ascultători în medie', list(zip(categories, [day.average for day in days], strict=True)))]
        if self.chosen:
            series.append(Series('Vârf', list(zip(categories, [day.peak for day in days], strict=True)),
                                 color='chart-compare', dashed=True))
        first, last = ro_short_day(audience.period.first), ro_short_day(audience.period.last)
        return PortalBarChart(
            categories=categories, series=series, height=CHART_HEIGHT, y_format=Format.number(),
            legend=bool(self.chosen), x_title='Ziua', label=f'Ascultători în medie pe zile, {first} – {last}',
        )

    def hour_chart(self, audience) -> PortalBarChart:
        categories = [f'{hour:02d}:00' for hour in range(len(audience.by_hour))]
        return PortalBarChart(
            categories=categories,
            series=[Series('Ascultători în medie', list(zip(categories, audience.by_hour, strict=True)))],
            height=CHART_HEIGHT, y_format=Format.number(), legend=False, x_title='Ora',
            label='Ascultători în medie la fiecare oră a zilei, ora României',
        )


class SongsView(StatsPage):
    url_name = 'songs'
    template = 'partners/songs.html'

    def get(self, request):
        self.search = request.GET.get('q', '').strip()[:LONGEST_SEARCH]
        self.sort = stats.sort_from(request.GET.get('sort'))
        try:
            self.page_number = max(int(request.GET.get('page', 1)), 1)
        except ValueError:
            self.page_number = 1
        return super().get(request)

    def kept_params(self) -> dict:
        return {'q': self.search, 'sort': self.sort if self.sort != stats.DEFAULT_SORT else ''}

    def page(self) -> dict:
        found = stats.songs(self.agreement.owner_id, self.stations, self.days, self.search, self.sort,
                            self.page_number) if self.stations else None
        return {
            'songs': found,
            'search': self.search,
            'sort': self.sort,
            'sorts': SORT_NAMES,
            'reviews_url': reviews_url(),
            'previous_url': self.link('songs', page=found.number - 1, **self.kept_params())
            if found and found.has_previous else '',
            'next_url': self.link('songs', page=found.number + 1, **self.kept_params())
            if found and found.has_next else '',
            'clear_url': self.link('songs'),
        }
