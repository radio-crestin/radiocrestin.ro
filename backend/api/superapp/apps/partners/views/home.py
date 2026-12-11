"""A partner's home in the admin (/portal/; radio_crestin/views/overview.py hands it partners): a station owner's
dashboard (dashboard_widgets.py) for all its stations or the one chosen (`?station=<id>`, kept in the session;
`?station=all` for all; another's station is a 404); a music producer's has no numbers yet. A new terms version
waiting for the partner's answer shows above it (views/pages.py terms_banner), and a station owner's stations that
still need its review (services/station_reviews.py: "Complete your stations' details", to My stations' tab)."""
from django.http import QueryDict
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.ui.dashboard.views import board
from superapp.apps.admin_portal.ui.pages import PageHeader

from .. import access
from ..dashboard_widgets import PAGE
from ..services import station_reviews, stats
from .pages import terms_banner

TITLE = _('Home')


def partner_home(request, context):
    context.update(title=TITLE, ui_page=PageHeader(title=TITLE), dashboard_template='partners/admin/home.html',
                   terms_banner=terms_banner(request))
    if not access.is_station_owner(request):
        return context
    context['stations_guide'] = stations_guide(request)
    stats.choose_station(request, request.GET.get('station'))
    owned = stats.owned_stations(request)
    chosen = stats.chosen_station(request, owned)
    title = chosen.title if chosen else _('All your stations')
    context.update(
        dashboard=board(request, PAGE, title=title),
        station_chip=station_chip(request, owned, chosen) if len(owned) > 1 else None,
    )
    return context


def stations_guide(request) -> dict | None:
    """How many of its stations wait for the owner's review, until none does."""
    owner = access.owner_for(request)
    left = station_reviews.count(owner)
    if not left:
        return None
    return {'left': left, 'total': owner.stations.filter(disabled=False).count()}


def station_chip(request, owned, chosen) -> dict:
    """The station picker, as the dashboard's toolbar chips are ({name, label, value, options}): every option keeps the
    page's dates."""
    def query(value):
        params = QueryDict(mutable=True)
        params.update({name: value for name, value in request.GET.items() if name != 'station'})
        params['station'] = value
        return params.urlencode()

    options = [{'label': _('All stations'), 'query': query(stats.ALL), 'current': chosen is None}]
    options += [{'label': station.title, 'query': query(station.pk), 'current': chosen == station} for station in owned]
    return {'name': 'station', 'label': _('Station'), 'value': chosen.title if chosen else _('All stations'),
            'options': options}
